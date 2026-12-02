#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
target="${1:?usage: promote.sh <standby-to-promote> <fenced-old-primary>}"
fenced="${2:?usage: promote.sh <standby-to-promote> <fenced-old-primary>}"
fence_record="${FENCE_DIR}/${fenced}.json"
[[ -f "$fence_record" ]] || { echo "ERROR: no verified local fence evidence for ${fenced}. Run/verify the fence step first." >&2; exit 40; }

qassert_local_fence_evidence "$fenced"
if qcompose ps --status running --services | grep -qx "$fenced"; then
  echo "ERROR: fenced old primary ${fenced} is running again; promotion blocked." >&2
  exit 39
fi
qassert_standby "$target"

recorded_system_id="$(python3 - "$fence_record" <<'PYJSON'
import json, pathlib, sys
print(json.loads(pathlib.Path(sys.argv[1]).read_text()).get("postgres_system_identifier", ""))
PYJSON
)"
target_system_id="$(qpsql_admin "$target" -Atqc 'SELECT system_identifier FROM pg_control_system()')"
[[ -n "$recorded_system_id" && "$recorded_system_id" == "$target_system_id" ]] || {
  echo "ERROR: target ${target} PostgreSQL system_identifier does not match fenced cluster evidence." >&2
  exit 38
}

final_lsn="$(python3 - "$fence_record" <<'PYJSON'
import json, pathlib, sys
print(json.loads(pathlib.Path(sys.argv[1]).read_text())["final_primary_flush_lsn_after_app_freeze"])
PYJSON
)"
fence_target="$(python3 - "$fence_record" <<'PYJSON'
import json, pathlib, sys
print(json.loads(pathlib.Path(sys.argv[1]).read_text()).get("promotion_target") or "")
PYJSON
)"
if [[ -n "$fence_target" && "$fence_target" != "$target" ]]; then
  echo "ERROR: fence record designated ${fence_target} as the promotion target, not ${target}." >&2
  exit 41
fi

target_receive="$(qpsql_admin "$target" -Atqc "SELECT COALESCE(pg_last_wal_receive_lsn(), '0/0'::pg_lsn)")"
target_int="$(qlsn_to_int "$target_receive")"
final_int="$(qlsn_to_int "$final_lsn")"
(( target_int >= final_int )) || {
  echo "ERROR: ${target} receive LSN ${target_receive} is behind fence watermark ${final_lsn}; promotion blocked." >&2
  exit 42
}

# Do not promote a node that is behind another available standby.
for peer in pg-a pg-b pg-c; do
  [[ "$peer" == "$target" || "$peer" == "$fenced" ]] && continue
  if qcompose ps --status running --services | grep -qx "$peer"; then
    peer_recovery="$(qpsql_admin "$peer" -Atqc 'SELECT pg_is_in_recovery()')"
    if [[ "$peer_recovery" == "f" ]]; then
      echo "ERROR: another writable primary (${peer}) is still running; refusing promotion of ${target}." >&2
      exit 43
    fi
    peer_receive="$(qpsql_admin "$peer" -Atqc "SELECT COALESCE(pg_last_wal_receive_lsn(), '0/0'::pg_lsn)")"
    peer_int="$(qlsn_to_int "$peer_receive")"
    if (( peer_int > target_int )); then
      echo "ERROR: ${peer} has a fresher receive LSN (${peer_receive}) than ${target} (${target_receive}). Promote the freshest eligible standby." >&2
      exit 44
    fi
  fi
done

for attempt in $(seq 1 120); do
  target_replay="$(qpsql_admin "$target" -Atqc "SELECT COALESCE(pg_last_wal_replay_lsn(), '0/0'::pg_lsn)")"
  replay_int="$(qlsn_to_int "$target_replay")"
  (( replay_int >= final_int )) && break
  [[ "$attempt" -eq 120 ]] && { echo "ERROR: ${target} replay is still behind ${final_lsn}." >&2; exit 44; }
  sleep 1
done

echo "Promoting ${target}; fenced old primary=${fenced}; fence watermark=${final_lsn}."
qcompose exec -T "$target" bash -ec 'pg_ctl -D "$PGDATA" promote -w -t 60'
qassert_primary "$target"

# The app role should have been disabled and synchronously replicated before
# fencing. For an emergency path, disable it locally before opening traffic.
app_login="$(qpsql_admin "$target" -Atqc "SELECT rolcanlogin FROM pg_roles WHERE rolname='dr_app'")"
if [[ "$app_login" == "t" ]]; then
  qpsql_admin "$target" -c "BEGIN; SET LOCAL synchronous_commit=local; ALTER ROLE dr_app NOLOGIN; COMMIT;"
  app_login="$(qpsql_admin "$target" -Atqc "SELECT rolcanlogin FROM pg_roles WHERE rolname='dr_app'")"
fi
[[ "$app_login" == "f" ]] || {
  echo "ERROR: dr_app is not confirmed NOLOGIN on promoted primary ${target}; keeping traffic closed." >&2
  exit 45
}

mkdir -p "$STATE_DIR"
python3 - "$STATE_DIR/authority.json" "$target" "$fenced" "$final_lsn" <<'PYJSON'
import datetime, json, pathlib, sys
path, current, previous, lsn = sys.argv[1:]
p = pathlib.Path(path)
old = json.loads(p.read_text()) if p.exists() else {"epoch": 0}
payload = {
  "epoch": int(old.get("epoch", 0)) + 1,
  "current_primary": current,
  "previous_primary": previous,
  "promoted_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
  "fence_watermark_lsn": lsn,
  "mode": "local-lab-host-fencing-and-postgresql-promotion"
}
p.write_text(json.dumps(payload, indent=2) + "\n")
PYJSON

echo "${target} is now PostgreSQL primary. dr_app remains NOLOGIN."
echo "Rewire/recover one standby, prove sync_state=quorum, then explicitly enable application writes."

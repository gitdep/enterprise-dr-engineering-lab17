#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:?usage: fence-primary.sh <current-primary>}"

if [[ "${CONFIRM_FENCE:-}" != "YES" ]]; then
  echo "Refusing to fence without CONFIRM_FENCE=YES." >&2
  exit 30
fi
: "${FENCE_REASON:?Set FENCE_REASON to a short incident/change reference.}"
qassert_primary "$service"
current_primary="$(qcurrent_primary)"
[[ "$current_primary" == "$service" ]] || {
  echo "ERROR: ${service} is not the unique current primary (detected ${current_primary})." >&2
  exit 29
}
qassert_quorum "$service" 1

cat <<'WARNING'
LAB-ONLY FENCING:
This script disables the dr_app login, terminates its sessions, then SIGKILLs
one local Docker container using the host Docker daemon. It is not production
STONITH, cloud fencing, a distributed lease, or an independent quorum system.
WARNING

# Freeze the lab application identity. This ALTER ROLE commit is synchronously
# acknowledged by at least one eligible standby before the primary is stopped.
# Bound the fence transaction. If the sync acknowledgement cannot be obtained,
# psql exits non-zero and this script stops before SIGKILL/promotion.
qcompose exec -T -e 'PGOPTIONS=-c statement_timeout=15000' "$service" \
  psql -X -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" \
  -c "ALTER ROLE dr_app NOLOGIN;"
qpsql_admin "$service" -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename='dr_app' AND pid <> pg_backend_pid();"
active="$(qpsql_admin "$service" -Atqc "SELECT COUNT(*) FROM pg_stat_activity WHERE usename='dr_app' AND pid <> pg_backend_pid() AND xact_start IS NOT NULL")"
if [[ "$active" != "0" ]]; then
  echo "ERROR: ${active} dr_app transaction(s) remain; do not fence yet." >&2
  exit 31
fi

final_lsn="$(qpsql_admin "$service" -Atqc 'SELECT pg_current_wal_flush_lsn()')"
system_identifier="$(qpsql_admin "$service" -Atqc 'SELECT system_identifier FROM pg_control_system()')"
if [[ -n "${FENCE_PROMOTION_TARGET:-}" ]]; then
  echo "Waiting for intended promotion target ${FENCE_PROMOTION_TARGET} to replay through ${final_lsn} before fencing."
  qwait_replay_through "$service" "$FENCE_PROMOTION_TARGET" "$final_lsn" "${FENCE_CATCHUP_TIMEOUT:-120}"
fi
container_id="$(qcompose ps -q "$service")"
[[ -n "$container_id" ]] || { echo "ERROR: cannot resolve container ID for ${service}." >&2; exit 32; }
qcompose kill -s SIGKILL "$service"
if qcompose ps --status running --services | grep -qx "$service"; then
  echo "ERROR: ${service} still appears to be running; fencing is not proven." >&2
  exit 33
fi

mkdir -p "$FENCE_DIR"
python3 - "$FENCE_DIR/${service}.json" "$service" "$container_id" "$final_lsn" "$system_identifier" "$FENCE_REASON" "${FENCE_PROMOTION_TARGET:-}" <<'PYJSON'
import datetime, json, pathlib, sys
path, node, container_id, final_lsn, system_identifier, reason, promotion_target = sys.argv[1:]
payload = {
    "node": node,
    "container_id": container_id,
    "fenced_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "method": "docker-host SIGKILL (local lab only)",
    "final_primary_flush_lsn_after_app_freeze": final_lsn,
    "postgres_system_identifier": system_identifier,
    "application_role": "dr_app",
    "application_role_disabled": True,
    "promotion_target": promotion_target or None,
    "reason": reason,
    "verified_container_stopped": True,
}
pathlib.Path(path).write_text(json.dumps(payload, indent=2) + "\n")
PYJSON

echo "FENCE VERIFIED (local lab): ${service} stopped; final flush LSN=${final_lsn}."
echo "Evidence: ${FENCE_DIR}/${service}.json"

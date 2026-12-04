#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/../kafka/lib.sh"

p5_require_docker
p5_ensure_env

direction="${P7X_DIRECTION:-}"
if [[ "$direction" != A_TO_B && "$direction" != B_TO_A ]]; then
  echo "P7X_DIRECTION must be A_TO_B or B_TO_A" >&2
  exit 2
fi
if [[ "${P7X_CONFIRM_SOURCE_FROZEN:-NO}" != YES || "${P7X_CONFIRM_CONSUMER_STOPPED:-NO}" != YES ]]; then
  echo "Refusing to change MM2 direction. Confirm source producers are frozen and the old consumer is stopped." >&2
  echo "Set P7X_CONFIRM_SOURCE_FROZEN=YES and P7X_CONFIRM_CONSUMER_STOPPED=YES only after enforcing both controls." >&2
  exit 3
fi

config="${P5_DIR}/config/mm2.properties"
state_dir="${ROOT_DIR}/.dr-kafka/phase7"
mkdir -p "$state_dir"
backup="${state_dir}/mm2.before-${direction}-$(date -u +%Y%m%dT%H%M%SZ)-$$.properties"

current="$(python3 - "$config" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
values = {}
for key in ("A->B.enabled", "B->A.enabled"):
    found = re.findall(r"^\s*" + re.escape(key) + r"\s*=\s*(true|false)\s*$", text, re.M | re.I)
    if len(found) != 1:
        raise SystemExit(f"ERROR: expected exactly one {key} property")
    values[key] = found[0].lower() == "true"
if values["A->B.enabled"] == values["B->A.enabled"]:
    raise SystemExit("ERROR: MM2 must have exactly one enabled replication direction")
print("A_TO_B" if values["A->B.enabled"] else "B_TO_A")
PY
)"

changed=YES
if [[ "$current" == "$direction" ]]; then
  changed=NO
  backup=""
  echo "MM2 is already configured for ${direction}; recording fresh operator attestation."
  if ! p5_compose ps --status running --services | grep -qx mm2; then
    p5_compose up -d --no-deps mm2
  fi
else
  cp "$config" "$backup"
  echo "Current MM2 direction: ${current}; requested: ${direction}."
  echo "Stopping MM2 before changing direction..."
  p5_compose stop mm2

  new_config="$(mktemp "${config}.XXXXXX")"
  cleanup_tmp() { rm -f "$new_config"; }
  trap cleanup_tmp EXIT
  PYTHONPATH="${P5_DIR}" python3 - "$config" "$new_config" "$direction" <<'PY'
import re, sys
from pathlib import Path
from app.failback import render_mm2_config
source, destination, direction = sys.argv[1:]
base = Path(source).read_text(encoding="utf-8")
rendered = render_mm2_config(
    base,
    direction=direction,
    topic="dr.events.payments",
    group_id="dr-p7x-integrated-ledger",
)
active = "A->B" if direction == "A_TO_B" else "B->A"
rendered = re.sub(
    rf"(?m)^{re.escape(active)}\.topics\s*=.*$",
    lambda _match: f"{active}.topics = ^dr\\\\.events\\\\.(payments|replication-probe)$",
    rendered,
)
rendered = re.sub(
    rf"(?m)^{re.escape(active)}\.groups\s*=.*$",
    rf"{active}.groups = (dr-ledger-consumer|dr-p7x-integrated-ledger)",
    rendered,
)
Path(destination).write_text(rendered, encoding="utf-8")
PY
  mv "$new_config" "$config"

  # Validate the edited file while MM2 is still stopped. If unsafe, restore
  # the prior config and leave the connector down for explicit inspection.
  if ! python3 - "$config" "$direction" <<'PYVALIDATE'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
expected = sys.argv[2]
active = "A->B" if expected == "A_TO_B" else "B->A"
for flow, state in ((active, "true"), ("B->A" if active == "A->B" else "A->B", "false")):
    values = re.findall(r"^\s*" + re.escape(flow + ".enabled") + r"\s*=\s*(true|false)\s*$", text, re.M | re.I)
    if values != [state]:
        raise SystemExit(f"ERROR: post-write MM2 direction validation failed for {flow}")
if "dr-p7x-integrated-ledger" not in text or r"dr\\.events\\.(payments|replication-probe)" not in text:
    raise SystemExit("ERROR: integrated group or literal-dot topic regex is missing from MM2 filters")
print(f"PASS: MM2 config enables only {expected} and includes the integrated ledger group.")
PYVALIDATE
  then
    cp "$backup" "$config"
    echo "ERROR: invalid MM2 config; restored the prior config and left MM2 stopped." >&2
    exit 6
  fi

  if ! p5_compose up -d --no-deps --force-recreate mm2; then
    echo "ERROR: MM2 failed to start with ${direction}. Restoring saved config and leaving MM2 stopped." >&2
    p5_compose stop mm2 >/dev/null 2>&1 || true
    cp "$backup" "$config"
    exit 4
  fi
fi

for attempt in $(seq 1 30); do
  if p5_compose ps --status running --services | grep -qx mm2; then
    break
  fi
  if [[ "$attempt" -eq 30 ]]; then
    echo "ERROR: MM2 did not become running. Stopping it; manual inspection required." >&2
    p5_compose stop mm2 >/dev/null 2>&1 || true
    if [[ "$changed" == YES ]]; then cp "$backup" "$config"; fi
    exit 5
  fi
  sleep 2
done

# Persist the operator acknowledgement for this exact MM2 direction.
mkdir -p "${ROOT_DIR}/.dr-phase7"
python3 - "${ROOT_DIR}/.dr-phase7/events.jsonl" "$current" "$direction" "$backup" "$changed" <<'PY_AUDIT'
import json, os, sys, uuid
from datetime import datetime, timezone
path, previous, current, backup, changed = sys.argv[1:]
record = {
    "event_id": str(uuid.uuid4()),
    "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "event": "mm2_direction_attested",
    "previous_direction": previous,
    "direction": current,
    "direction_changed": changed == "YES",
    "backup_config": os.path.basename(backup) if backup else None,
    "source_frozen_attested": True,
    "old_consumer_stopped_attested": True,
}
with open(path, "a", encoding="utf-8") as handle:
    handle.write(json.dumps(record, sort_keys=True) + "\n")
    handle.flush()
    os.fsync(handle.fileno())
PY_AUDIT

echo "MM2 is running in ${direction}. Direction attestation recorded; prior config backup: ${backup:-none}."
echo "Next: run p7x-consume on the new active Region, then p7x-commit. p7x-plan is a pre-promotion gate."

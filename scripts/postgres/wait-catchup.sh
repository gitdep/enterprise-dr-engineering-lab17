#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
max_wait="${1:-60}"
assert_service_running pg-a
assert_service_running pg-b
assert_primary pg-a
assert_standby pg-b

target_lsn="$(psql_service pg-a -Atqc 'SELECT pg_current_wal_flush_lsn()')"
echo "Waiting for pg-b replay to reach primary flush LSN ${target_lsn}..."
for attempt in $(seq 1 "$max_wait"); do
  caught_up="$(psql_service pg-b -Atqc "SELECT CASE WHEN pg_last_wal_replay_lsn() >= '${target_lsn}'::pg_lsn THEN 'yes' ELSE 'no' END")"
  if [[ "$caught_up" == "yes" ]]; then
    echo "Standby replay reached ${target_lsn}."
    exit 0
  fi
  sleep 1
done

echo "ERROR: standby did not catch up to ${target_lsn} within ${max_wait}s." >&2
"${ROOT_DIR}/scripts/postgres/lag.sh" || true
exit 1

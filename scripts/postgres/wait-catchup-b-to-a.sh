#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
max_wait="${1:-60}"
assert_service_running pg-b
assert_service_running pg-a
assert_primary pg-b
assert_standby pg-a

target_lsn="$(psql_service pg-b -Atqc 'SELECT pg_current_wal_flush_lsn()')"
echo "Waiting for pg-a replay to reach current writer B flush LSN ${target_lsn}..."
for attempt in $(seq 1 "$max_wait"); do
  caught_up="$(psql_service pg-a -Atqc "SELECT CASE WHEN pg_last_wal_replay_lsn() >= '${target_lsn}'::pg_lsn THEN 'yes' ELSE 'no' END")"
  if [[ "$caught_up" == "yes" ]]; then
    echo "Region A has replayed through ${target_lsn}."
    exit 0
  fi
  sleep 1
done

echo "ERROR: Region A did not catch up within ${max_wait}s." >&2
exit 1

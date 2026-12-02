#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

if [[ "${CONFIRM_WRITE_FREEZE:-}" != "YES" ]]; then
  echo "Refusing cutover. Set CONFIRM_WRITE_FREEZE=YES after application writes are frozen." >&2
  exit 30
fi

assert_service_running pg-a
assert_service_running pg-b
assert_standby pg-a
assert_primary pg-b

# Capture the final writer LSN only after the application write freeze has been
# applied externally. Also reject outstanding transactions before stopping B.
active_transactions="$(psql_service pg-b -Atqc "SELECT COUNT(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() AND xact_start IS NOT NULL")"
if [[ "${active_transactions}" != "0" ]]; then
  echo "ERROR: ${active_transactions} open transactions remain on Region B; drain them before cutover." >&2
  exit 32
fi

# The local lab stops B after capturing its final flush LSN; this fences its writer.
final_lsn="$(psql_service pg-b -Atqc 'SELECT pg_current_wal_flush_lsn()')"
echo "Final Region B flush LSN: ${final_lsn}"
echo "Stopping Region B to fence the old writer..."
compose stop pg-b

# Compare the stopped writer's final durable LSN with A's replay position.
for attempt in $(seq 1 60); do
  replay_lsn="$(psql_service pg-a -Atqc 'SELECT pg_last_wal_replay_lsn()')"
  caught_up="$(psql_service pg-a -Atqc "SELECT CASE WHEN pg_last_wal_replay_lsn() >= '${final_lsn}'::pg_lsn THEN 'yes' ELSE 'no' END")"
  if [[ "$caught_up" == "yes" ]]; then break; fi
  if [[ "$attempt" -eq 60 ]]; then
    echo "ERROR: Region A did not replay final LSN ${final_lsn}. Do not promote." >&2
    exit 31
  fi
  sleep 1
done

echo "Region A caught up through ${final_lsn}; promoting A..."
compose exec -T pg-a bash -ec 'pg_ctl -D "$PGDATA" promote -w -t 60'
assert_primary pg-a
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-a

echo "Failback cutover complete. Region A is the writer. Region B remains stopped."
echo "Next: re-seed Region B from A, start it, and verify A->B streaming before declaring DR posture restored."

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
assert_service_running pg-a
assert_service_running pg-b

role_a="$(psql_service pg-a -Atqc "SELECT CASE WHEN pg_is_in_recovery() THEN 'standby' ELSE 'primary' END")"
role_b="$(psql_service pg-b -Atqc "SELECT CASE WHEN pg_is_in_recovery() THEN 'standby' ELSE 'primary' END")"

if [[ "${role_a}" == "primary" && "${role_b}" == "standby" ]]; then
  primary=pg-a; standby=pg-b
elif [[ "${role_b}" == "primary" && "${role_a}" == "standby" ]]; then
  primary=pg-b; standby=pg-a
else
  echo "ERROR: expected exactly one primary and one standby; detected A=${role_a}, B=${role_b}." >&2
  exit 2
fi

echo "Current writer: ${primary}; standby: ${standby}"
echo "===== Primary sender view (${primary}) ====="
psql_service "${primary}" -c "SELECT application_name, client_addr, state, sync_state, sent_lsn, write_lsn, flush_lsn, replay_lsn, pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_flush_lsn(), replay_lsn)::BIGINT) AS behind_primary_wal, replay_lag FROM pg_stat_replication;"
echo "===== Standby receive/replay view (${standby}) ====="
psql_service "${standby}" -c "SELECT pg_last_wal_receive_lsn() AS receive_lsn, pg_last_wal_replay_lsn() AS replay_lsn, pg_last_xact_replay_timestamp() AS last_replayed_transaction, pg_is_in_recovery() AS in_recovery;"

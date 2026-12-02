#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

for service in pg-a pg-b pg-c; do
  if qcompose ps --status running --services | grep -qx "$service"; then
    echo "===== ${service} ====="
    qpsql_admin "$service" -c "SELECT current_setting('server_version') AS version, pg_is_in_recovery() AS in_recovery, CASE WHEN pg_is_in_recovery() THEN pg_last_wal_replay_lsn()::text ELSE pg_current_wal_flush_lsn()::text END AS role_lsn;"
    qpsql_admin "$service" -c "SELECT rolname, rolcanlogin, rolconfig FROM pg_roles WHERE rolname = 'dr_app';" || true
    if [[ "$(qpsql_admin "$service" -Atqc 'SELECT pg_is_in_recovery()')" == "f" ]]; then
      echo "===== ${service} quorum configuration ====="
      qpsql_admin "$service" -c "SHOW synchronous_commit; SHOW synchronous_standby_names;"
      qpsql_admin "$service" -c "SELECT application_name, state, sync_state, sent_lsn, write_lsn, flush_lsn, replay_lsn FROM pg_stat_replication ORDER BY application_name;"
    else
      echo "===== ${service} WAL receiver ====="
      qpsql_admin "$service" -c "SELECT status, sender_host, written_lsn, flushed_lsn, received_tli, latest_end_lsn FROM pg_stat_wal_receiver;" || true
    fi
  else
    echo "===== ${service}: STOPPED ====="
  fi
done

primary="$(qcurrent_primary 2>/dev/null || true)"
if [[ -n "$primary" ]]; then
  echo "Current writer: ${primary}"
  qpsql_admin "$primary" -c "SELECT COUNT(*) FILTER (WHERE state='streaming' AND sync_state='quorum') AS connected_quorum_candidates, COUNT(*) AS total_senders FROM pg_stat_replication;"
fi

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

for service in pg-a pg-b; do
  if compose ps --status running --services | grep -qx "$service"; then
    echo "===== ${service} ====="
    psql_service "$service" -c "SELECT current_setting('server_version') AS version, pg_is_in_recovery() AS in_recovery, CASE WHEN pg_is_in_recovery() THEN pg_last_wal_replay_lsn()::text ELSE pg_current_wal_flush_lsn()::text END AS role_lsn;"
  else
    echo "===== ${service}: STOPPED ====="
  fi
done

for service in pg-a pg-b; do
  if compose ps --status running --services | grep -qx "$service"; then
    in_recovery="$(psql_service "$service" -Atqc 'SELECT pg_is_in_recovery()')"
    if [[ "${in_recovery}" == "f" ]]; then
      echo "===== ${service} replication senders ====="
      psql_service "$service" -c "SELECT application_name, client_addr, state, sync_state, sent_lsn, write_lsn, flush_lsn, replay_lsn, write_lag, flush_lag, replay_lag FROM pg_stat_replication;" || true
    fi
  fi
done

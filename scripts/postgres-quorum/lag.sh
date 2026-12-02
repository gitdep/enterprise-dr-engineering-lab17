#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
primary="$(qcurrent_primary)"
echo "Current writer: ${primary}"
qpsql_admin "$primary" -c "SELECT application_name, client_addr, state, sync_state, sent_lsn, write_lsn, flush_lsn, replay_lsn, pg_size_pretty(GREATEST(0, pg_wal_lsn_diff(pg_current_wal_flush_lsn(), flush_lsn))::bigint) AS flush_gap, pg_size_pretty(GREATEST(0, pg_wal_lsn_diff(pg_current_wal_flush_lsn(), replay_lsn))::bigint) AS replay_gap FROM pg_stat_replication ORDER BY application_name;"
for standby in pg-a pg-b pg-c; do
  [[ "$standby" == "$primary" ]] && continue
  if qcompose ps --status running --services | grep -qx "$standby"; then
    recovery="$(qpsql_admin "$standby" -Atqc 'SELECT pg_is_in_recovery()')"
    if [[ "$recovery" == "t" ]]; then
      echo "===== ${standby} receive/replay ====="
      qpsql_admin "$standby" -c "SELECT pg_last_wal_receive_lsn() AS receive_lsn, pg_last_wal_replay_lsn() AS replay_lsn, pg_last_xact_replay_timestamp() AS last_replayed_transaction, pg_is_in_recovery() AS in_recovery;"
    fi
  fi
done

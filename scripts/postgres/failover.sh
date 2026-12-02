#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

max_lag_bytes="${1:-0}"
if [[ "${CONFIRM_WRITE_FREEZE:-}" != "YES" ]]; then
  echo "Refusing failover simulation without a confirmed application write freeze. Set CONFIRM_WRITE_FREEZE=YES." >&2
  exit 3
fi
if [[ ! "$max_lag_bytes" =~ ^[0-9]+$ ]]; then
  echo "Usage: $0 [max_lag_bytes]" >&2; exit 2
fi

assert_service_running pg-a
assert_service_running pg-b
assert_primary pg-a
assert_standby pg-b

active_transactions="$(psql_service pg-a -Atqc "SELECT COUNT(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() AND xact_start IS NOT NULL")"
if [[ "${active_transactions}" != "0" ]]; then
  echo "ERROR: ${active_transactions} open transactions remain on Region A; drain them before the lab failover." >&2
  exit 4
fi
primary_lsn="$(psql_service pg-a -Atqc 'SELECT pg_current_wal_flush_lsn()')"
standby_lsn="$(psql_service pg-b -Atqc "SELECT COALESCE(pg_last_wal_replay_lsn(), '0/0'::pg_lsn)")"
lag_bytes="$(psql_service pg-a -Atqc "SELECT GREATEST(0, ceil(pg_wal_lsn_diff('${primary_lsn}'::pg_lsn, '${standby_lsn}'::pg_lsn)))::BIGINT")"
echo "Pre-failover primary flush LSN: ${primary_lsn}"
echo "Pre-failover standby replay LSN: ${standby_lsn}"
echo "Observed WAL byte gap: ${lag_bytes}"
echo "Allowed lab threshold: ${max_lag_bytes} bytes"

if (( lag_bytes > max_lag_bytes )); then
  echo "BLOCKED: observed WAL gap exceeds the configured gate. Primary will NOT be stopped." >&2
  exit 10
fi

cat <<'WARNING'
This is a destructive local lab exercise. It sends SIGKILL to Region A to
simulate abrupt primary loss, then promotes Region B. Do not use this script
against production systems. Real production fencing must be independent of
the failed Region and enforce writer epochs at the data plane.
WARNING

compose kill -s SIGKILL pg-a
sleep 2

if compose ps --status running --services | grep -qx pg-a; then
  echo "ERROR: pg-a still appears to be running; refusing promotion." >&2
  exit 11
fi

compose exec -T pg-b bash -ec 'pg_ctl -D "$PGDATA" promote -w -t 60'
assert_primary pg-b

echo "Region B is now the local lab primary. Validate ledger before writes."
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b

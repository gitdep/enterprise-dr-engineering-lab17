#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "PASS: $*"; }
stage() { echo; echo "[PHASE 3] $*"; }

command -v docker >/dev/null 2>&1 || fail "Docker CLI is required."
docker compose version >/dev/null 2>&1 || fail "Docker Compose plugin is required."

CONFIRM_RESET=YES "${ROOT_DIR}/scripts/postgres-quorum/reset.sh"
"${ROOT_DIR}/scripts/postgres-quorum/up.sh"

# The primary must see both named standbys as synchronous quorum candidates.
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-a 2 120
qpsql_admin pg-a -c "SELECT application_name,state,sync_state,flush_lsn FROM pg_stat_replication ORDER BY application_name;"
pass "ANY 1 quorum is established across pg_b and pg_c"
"${ROOT_DIR}/scripts/postgres-quorum/verify-sync-policy.sh" pg-a
app_sync="$(qpsql_app pg-a -Atqc 'SHOW synchronous_commit')"
[[ "$app_sync" == "on" ]] || fail "dr_app session default synchronous_commit is ${app_sync}, expected on"
pass "application role defaults to synchronous_commit=on"

"${ROOT_DIR}/scripts/postgres-quorum/write-transfer.sh" pg-a alice merchant 11000 phase3-initial-001
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-a pg-b 120
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-a pg-c 120
pass "synchronous write is present on both standbys after catch-up"

# Disconnect one standby. ANY 1 of two must still allow commits through the other.
pg_b_id="$(qcompose ps -q pg-b)"
docker network disconnect enterprise-dr-pg-quorum-net "$pg_b_id"
for attempt in $(seq 1 30); do
  count="$(qpsql_admin pg-a -Atqc "SELECT COUNT(*) FROM pg_stat_replication WHERE application_name='pg_c' AND state='streaming' AND sync_state='quorum'")"
  [[ "$count" == "1" ]] && break
  sleep 1
done
[[ "${count:-0}" == "1" ]] || fail "pg_c did not remain as the available quorum standby after pg_b disconnect"
"${ROOT_DIR}/scripts/postgres-quorum/write-transfer.sh" pg-a alice merchant 12000 phase3-one-standby-loss-001
pass "one standby loss is tolerated while one quorum candidate remains"
docker network connect --alias pg-b enterprise-dr-pg-quorum-net "$pg_b_id"
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-a 2 120
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-a pg-b 120

# With both standbys unavailable, demonstrate that an application write waits
# for synchronous acknowledgement. Do NOT use statement_timeout and then assume
# the transaction rolled back: PostgreSQL can cancel the sync-replication wait
# after the commit record is durable locally, making the client outcome ambiguous.
pg_c_id="$(qcompose ps -q pg-c)"
stage "Disconnect both standbys and verify no synchronous candidate remains"
docker network disconnect enterprise-dr-pg-quorum-net "$pg_b_id"
docker network disconnect enterprise-dr-pg-quorum-net "$pg_c_id"
for attempt in $(seq 1 30); do
  count="$(qpsql_admin pg-a -Atqc "SELECT COUNT(*) FROM pg_stat_replication WHERE state='streaming' AND sync_state='quorum'")"
  [[ "$count" == "0" ]] && break
  sleep 1
done
[[ "${count:-1}" == "0" ]] || fail "primary still reports a quorum candidate after both standby links were removed"
echo "Confirmed: pg-a has zero streaming quorum candidates."

# Start one INSERT in the background. It must remain in PostgreSQL's synchronous
# replication wait state and must not be visible to a separate reader until a
# standby reconnects and acknowledges the commit.
marker="phase3-no-quorum-$(date -u +%s)-$$"
probe_log="$(mktemp "${TMPDIR:-/tmp}/pgq-no-quorum.XXXXXX")"
echo "Starting application INSERT; waiting to observe SyncRep in pg_stat_activity..."
qcompose exec -T -e "PGPASSWORD=${APP_PASSWORD:-local_only_app_password}" pg-a \
  psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -U dr_app -d "${POSTGRES_DB:-dr_lab}" \
  -c "INSERT INTO dr_lab.dr_probe(marker) VALUES ('${marker}')" >"${probe_log}" 2>&1 &
probe_pid=$!

sync_wait_seen=0
for attempt in $(seq 1 15); do
  active_wait="$(qpsql_admin pg-a -Atqc \
    "SELECT COUNT(*) FROM pg_stat_activity WHERE usename='dr_app' AND datname='${POSTGRES_DB:-dr_lab}' AND state='active' AND wait_event IN ('SyncRep','WaitForStandbyConfirmation') AND query ILIKE '%dr_probe%'")"
  if [[ "${active_wait:-0}" -ge 1 ]]; then
    sync_wait_seen=1
    break
  fi
  if ! kill -0 "$probe_pid" 2>/dev/null; then
    set +e
    wait "$probe_pid"
    early_rc=$?
    set -e
    cat "$probe_log" >&2 || true
    fail "no-quorum INSERT exited early (rc=${early_rc}); expected an observable synchronous-replication wait"
  fi
  sleep 1
done
[[ "$sync_wait_seen" == "1" ]] || {
  qpsql_admin pg-a -c "SELECT pid,usename,state,wait_event_type,wait_event,query FROM pg_stat_activity WHERE datname='${POSTGRES_DB:-dr_lab}' ORDER BY pid;" >&2 || true
  fail "did not observe the application INSERT waiting for synchronous replication within 15 seconds"
}
probe_count="$(qpsql_admin pg-a -Atqc "SELECT COUNT(*) FROM dr_lab.dr_probe WHERE marker='${marker}'")"
[[ "$probe_count" == "0" ]] || fail "probe became visible before a synchronous standby acknowledgement"
pass "application INSERT is blocked in synchronous-replication wait while both standbys are unavailable"

# Reconnect one standby. Its durable WAL acknowledgement releases the waiting
# COMMIT; then reconnect the second standby and restore the full candidate set.
echo "Reconnecting pg-b to satisfy ANY 1 quorum and release the pending commit..."
docker network connect --alias pg-b enterprise-dr-pg-quorum-net "$pg_b_id"
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-a 1 120
for attempt in $(seq 1 30); do
  if ! kill -0 "$probe_pid" 2>/dev/null; then break; fi
  sleep 1
done
if kill -0 "$probe_pid" 2>/dev/null; then
  echo "Timed out waiting for the probe client after pg-b reconnected." >&2
  qpsql_admin pg-a -c "SELECT pid,usename,state,wait_event_type,wait_event,query FROM pg_stat_activity WHERE usename='dr_app';" >&2 || true
  fail "pending synchronous INSERT did not finish after pg-b restored quorum"
fi
set +e
wait "$probe_pid"
write_rc=$?
set -e
if [[ "$write_rc" != "0" ]]; then
  cat "$probe_log" >&2 || true
  fail "pending application INSERT failed after pg-b restored quorum (rc=${write_rc})"
fi
probe_count="$(qpsql_admin pg-a -Atqc "SELECT COUNT(*) FROM dr_lab.dr_probe WHERE marker='${marker}'")"
[[ "$probe_count" == "1" ]] || fail "probe was not committed exactly once after quorum returned"
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-a pg-b 120
pass "commit waited without quorum and completed after one synchronous standby returned"

stage "Reconnect pg-c and restore both synchronous quorum candidates"
docker network connect --alias pg-c enterprise-dr-pg-quorum-net "$pg_c_id"
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-a 2 120
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-a pg-c 120

stage "Fence pg-a, promote pg-b, and rewire pg-c to the new timeline"
# Controlled local host fencing, promotion of the intended freshest standby,
# and re-pointing the remaining standby to the new timeline.
CONFIRM_FENCE=YES FENCE_REASON="phase3 automated lifecycle" FENCE_PROMOTION_TARGET=pg-b \
  "${ROOT_DIR}/scripts/postgres-quorum/fence-primary.sh" pg-a
"${ROOT_DIR}/scripts/postgres-quorum/promote.sh" pg-b pg-a
"${ROOT_DIR}/scripts/postgres-quorum/rewire-standby.sh" pg-c pg-b region_c_from_b_slot
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-b 1 120
"${ROOT_DIR}/scripts/postgres-quorum/enable-writes.sh" pg-b
"${ROOT_DIR}/scripts/postgres-quorum/write-transfer.sh" pg-b alice merchant 13000 phase3-dr-primary-001
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-b pg-c 120
pass "A-to-B failover, host fencing, timeline follow and post-failover synchronous writes"

stage "Rejoin old pg-a to pg-b, then execute controlled B-to-A failback"
# Rejoin old A to current writer B using pg_rewind, then cut back to A.
"${ROOT_DIR}/scripts/postgres-quorum/failback-prepare.sh"
"${ROOT_DIR}/scripts/postgres-quorum/write-transfer.sh" pg-b alice merchant 14000 phase3-before-failback-001
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" pg-b pg-a 120
CONFIRM_FENCE=YES FENCE_REASON="phase3 failback to Region A" FENCE_PROMOTION_TARGET=pg-a \
  "${ROOT_DIR}/scripts/postgres-quorum/fence-primary.sh" pg-b
"${ROOT_DIR}/scripts/postgres-quorum/promote.sh" pg-a pg-b
"${ROOT_DIR}/scripts/postgres-quorum/rewire-standby.sh" pg-c pg-a region_c_return_slot
"${ROOT_DIR}/scripts/postgres-quorum/rewind-old-primary.sh" pg-b pg-a
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-a 2 120
"${ROOT_DIR}/scripts/postgres-quorum/enable-writes.sh" pg-a
"${ROOT_DIR}/scripts/postgres-quorum/validate-topology.sh"
pass "B-to-A failback, pg_rewind of old primary, and A-to-B/C quorum posture restored"

for service in pg-a pg-b pg-c; do
  count="$(qpsql_admin "$service" -Atqc 'SELECT COUNT(*) FROM dr_lab.ledger_transactions')"
  [[ "$count" == "5" ]] || fail "expected opening + four successful transfers on ${service}; found ${count}"
done
pass "financial ledger matches on all three nodes after failback"
echo "PostgreSQL Phase 3 synchronous quorum, fencing, promotion and failback lifecycle: PASS"

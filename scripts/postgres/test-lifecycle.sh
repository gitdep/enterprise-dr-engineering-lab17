#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "PASS: $*"; }

command -v docker >/dev/null 2>&1 || fail "Docker CLI is required."
docker compose version >/dev/null 2>&1 || fail "Docker Compose plugin is required."

# This test is deliberately destructive but limited to the named local lab volumes.
CONFIRM_RESET=YES "${ROOT_DIR}/scripts/postgres/reset.sh"
"${ROOT_DIR}/scripts/postgres/up.sh"

"${ROOT_DIR}/scripts/postgres/write-transfer.sh" pg-a alice bob 12500 phase2-a-to-b-001
"${ROOT_DIR}/scripts/postgres/write-transfer.sh" pg-a alice bob 12500 phase2-a-to-b-001
"${ROOT_DIR}/scripts/postgres/wait-catchup.sh" 120

count_a="$(psql_service pg-a -Atqc "SELECT COUNT(*) FROM dr_lab.ledger_transactions WHERE idempotency_key = 'phase2-a-to-b-001'")"
count_b="$(psql_service pg-b -Atqc "SELECT COUNT(*) FROM dr_lab.ledger_transactions WHERE idempotency_key = 'phase2-a-to-b-001'")"
[[ "$count_a" == "1" && "$count_b" == "1" ]] || fail "A->B replication or idempotency validation failed."
pass "A->B streaming replication and idempotency"

# Break the replication network briefly to prove the zero-gap promotion
# gate blocks while the standby has not replayed the new WAL.
pg_b_id="$(compose ps -q pg-b)"
docker network disconnect enterprise-dr-pg-lab-net "${pg_b_id}"
"${ROOT_DIR}/scripts/postgres/write-transfer.sh" pg-a alice bob 7000 phase2-lag-gate-001 >/dev/null
if CONFIRM_WRITE_FREEZE=YES "${ROOT_DIR}/scripts/postgres/failover.sh" 0 >/dev/null 2>&1; then
  fail "failover RPO gate accepted a non-zero WAL gap"
else
  gate_status=$?
  [[ "$gate_status" == "10" ]] || fail "failover gate returned unexpected exit code ${gate_status}"
fi
pass "failover promotion is blocked while WAL replay is behind"
docker network connect --alias pg-b enterprise-dr-pg-lab-net "${pg_b_id}"
"${ROOT_DIR}/scripts/postgres/wait-catchup.sh" 120

if "${ROOT_DIR}/scripts/postgres/write-transfer.sh" pg-a alice bob 999999999999 phase2-insufficient-funds-001 >/dev/null 2>&1; then
  fail "insufficient-funds transaction was accepted"
fi
pass "ledger refuses a debit that would create a negative account balance"

if "${ROOT_DIR}/scripts/postgres/write-transfer.sh" pg-a alice bob 13000 phase2-a-to-b-001 >/dev/null 2>&1; then
  fail "idempotency key with a different payload was accepted"
fi
pass "idempotency key payload mismatch is rejected"

CONFIRM_WRITE_FREEZE=YES "${ROOT_DIR}/scripts/postgres/failover.sh" 0
"${ROOT_DIR}/scripts/postgres/write-transfer.sh" pg-b alice merchant 25000 phase2-b-primary-001
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b
pass "B promotion and writes on the new primary"

"${ROOT_DIR}/scripts/postgres/failback-prepare.sh"
CONFIRM_WRITE_FREEZE=YES "${ROOT_DIR}/scripts/postgres/failback-cutover.sh"
"${ROOT_DIR}/scripts/postgres/reseed-b.sh"

"${ROOT_DIR}/scripts/postgres/lag.sh"
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-a
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b

final_a="$(psql_service pg-a -Atqc 'SELECT COUNT(*) FROM dr_lab.ledger_transactions')"
final_b="$(psql_service pg-b -Atqc 'SELECT COUNT(*) FROM dr_lab.ledger_transactions')"
[[ "$final_a" == "$final_b" ]] || fail "Final Region transaction counts differ: A=${final_a}, B=${final_b}."
[[ "$final_a" == "4" ]] || fail "Expected opening + three successful test transfers, found ${final_a}."
pass "B->A failback, A->B DR posture restoration, and ledger validation"
echo "PostgreSQL Phase 2 integration lifecycle: PASS"

#!/usr/bin/env bash
set -Eeuo pipefail

source "$(dirname "$0")/lib.sh"

# Explicit acknowledgement because this operation replaces the old
# PostgreSQL A data directory with a fresh physical backup from B.
if [[ "${CONFIRM_RESEED_A:-NO}" != "YES" ]]; then
  echo "ERROR: re-seeding PostgreSQL A replaces its existing PGDATA." >&2
  echo "Verify B is the authoritative primary and A is disposable." >&2
  echo "Then set CONFIRM_RESEED_A=YES." >&2
  exit 2
fi

echo "===== PREFLIGHT: RESEED A FROM B ====="

# B must be running and must be the only authoritative writer.
assert_service_running pg-b
assert_primary pg-b

# A must be stopped before its persistent volume can be replaced.
if compose ps --status running --services | grep -qx pg-a; then
  echo "ERROR: pg-a is running. Refusing to replace its data directory." >&2
  exit 40
fi

# Verify that the expected destination volume exists.
if ! docker volume inspect enterprise-dr-pg-lab-a >/dev/null 2>&1; then
  echo "ERROR: expected destination volume enterprise-dr-pg-lab-a is missing." >&2
  exit 41
fi

echo
echo "===== VALIDATE AUTHORITATIVE LEDGER ON B ====="
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b

echo
echo "===== RESEED A FROM B ====="
echo "Source      : pg-b (Primary)"
echo "Destination : pg-a (Stopped)"
echo "Slot        : region_a_reverse_slot"

# Compose service reseed-a-from-b mounts only pg_a_data.
# Its entrypoint refuses to proceed if the upstream is not a primary
# or if a local PostgreSQL server is accepting connections.
compose --profile maintenance run --rm --no-deps reseed-a-from-b

echo
echo "===== START REGION A AS STANDBY ====="
compose up -d pg-a

for attempt in $(seq 1 60); do
  if compose exec -T pg-a pg_isready \
      -U "${POSTGRES_USER:-dr_admin}" \
      -d "${POSTGRES_DB:-dr_lab}" >/dev/null 2>&1; then
    break
  fi

  if [[ "$attempt" -eq 60 ]]; then
    echo "ERROR: pg-a did not become ready." >&2
    compose logs --tail=100 pg-a >&2
    exit 42
  fi

  sleep 2
done

echo
echo "===== VERIFY POSTGRESQL ROLES ====="
assert_primary pg-b
assert_standby pg-a

echo
echo "===== WAIT FOR B -> A STREAMING ====="

streaming=0
for attempt in $(seq 1 60); do
  streaming="$(psql_service pg-b -Atqc \
    "SELECT count(*) FROM pg_stat_replication WHERE state = 'streaming'")"

  if [[ "$streaming" =~ ^[1-9][0-9]*$ ]]; then
    break
  fi

  if [[ "$attempt" -eq 60 ]]; then
    echo "ERROR: pg-a has not established streaming replication from pg-b." >&2
    compose logs --tail=100 pg-a pg-b >&2
    exit 43
  fi

  sleep 2
done

echo "Streaming replication connections from B: ${streaming}"

echo
echo "===== WAIT FOR WAL CATCH-UP ====="
"${ROOT_DIR}/scripts/postgres/wait-catchup-b-to-a.sh" 120

echo
echo "===== VALIDATE LEDGER ON BOTH REGIONS ====="
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-a

echo
echo "===== FINAL ROLE VALIDATION ====="
assert_primary pg-b
assert_standby pg-a

"${ROOT_DIR}/scripts/postgres/status.sh"

echo
echo "PASS: PostgreSQL DR topology restored: B primary -> A standby."

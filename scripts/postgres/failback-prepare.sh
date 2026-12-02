#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

assert_service_running pg-b
assert_primary pg-b
if compose ps --status running --services | grep -qx pg-a; then
  echo "ERROR: old Region A must be fenced/stopped before it can be re-seeded." >&2
  exit 20
fi

# This one-shot helper erases only the local pg_a_data volume after checking
# that no local postgres process is running, then takes a new base backup from B.
compose --profile maintenance run --rm --no-deps reseed-a-from-b
compose up -d pg-a

for attempt in $(seq 1 60); do
  if compose exec -T pg-a pg_isready -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" >/dev/null 2>&1; then break; fi
  if [[ "$attempt" -eq 60 ]]; then
    compose logs --tail=100 pg-a >&2
    echo "ERROR: re-seeded Region A did not start." >&2
    exit 21
  fi
  sleep 2
done

assert_standby pg-a
"${ROOT_DIR}/scripts/postgres/wait-catchup-b-to-a.sh" 120
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-a
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b
echo "Region A is a re-seeded standby of current production Region B."

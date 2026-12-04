#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

if [[ "${CONFIRM_RESEED_B:-}" != "YES" ]]; then
  echo "Refusing to erase Region B PGDATA. Set CONFIRM_RESEED_B=YES after verifying Region B is fenced and Region A is primary." >&2
  exit 19
fi
assert_service_running pg-a
assert_primary pg-a
if compose ps --status running --services | grep -qx pg-b; then
  echo "ERROR: Region B must be stopped before re-seeding." >&2
  exit 40
fi
compose --profile maintenance run --rm --no-deps reseed-b-from-a
compose up -d pg-b
for attempt in $(seq 1 60); do
  if compose exec -T pg-b pg_isready -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" >/dev/null 2>&1; then break; fi
  if [[ "$attempt" -eq 60 ]]; then compose logs --tail=100 pg-b >&2; exit 41; fi
  sleep 2
done
assert_standby pg-b
"${ROOT_DIR}/scripts/postgres/wait-catchup.sh" 120
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-a
"${ROOT_DIR}/scripts/postgres/validate-ledger.sh" pg-b
echo "Original DR topology restored: A primary -> B standby."

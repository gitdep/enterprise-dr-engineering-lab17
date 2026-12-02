#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${ROOT_DIR}/deploy/postgres/compose.yaml"
# Load the shell-compatible lab environment so both Compose interpolation and
# host-side checks use the same credentials. This file is git-ignored.
if [[ -f "${ROOT_DIR}/deploy/postgres/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/deploy/postgres/.env"
  set +a
fi

COMPOSE=(docker compose -f "${COMPOSE_FILE}")

compose() { "${COMPOSE[@]}" "$@"; }

psql_service() {
  local service="$1"; shift
  compose exec -T "${service}" psql -X -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" "$@"
}

assert_service_running() {
  local service="$1"
  if ! compose ps --status running --services | grep -qx "${service}"; then
    echo "ERROR: service ${service} is not running." >&2
    return 1
  fi
}

assert_primary() {
  local service="$1"
  local in_recovery
  in_recovery="$(psql_service "${service}" -Atqc 'SELECT pg_is_in_recovery()')"
  if [[ "${in_recovery}" != "f" ]]; then
    echo "ERROR: ${service} is not a writable primary (pg_is_in_recovery=${in_recovery})." >&2
    return 1
  fi
}

assert_standby() {
  local service="$1"
  local in_recovery
  in_recovery="$(psql_service "${service}" -Atqc 'SELECT pg_is_in_recovery()')"
  if [[ "${in_recovery}" != "t" ]]; then
    echo "ERROR: ${service} is not in recovery/standby mode (pg_is_in_recovery=${in_recovery})." >&2
    return 1
  fi
}

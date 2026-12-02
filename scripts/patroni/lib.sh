#!/usr/bin/env bash
set -Eeuo pipefail

P4_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
P4_COMPOSE_FILE="${P4_ROOT}/deploy/patroni/compose.yaml"
P4_ENV_FILE="${P4_ROOT}/deploy/patroni/.env"

p4_compose() {
  docker compose --env-file "${P4_ENV_FILE}" -f "${P4_COMPOSE_FILE}" "$@"
}

p4_require_docker() {
  command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker CLI is required" >&2; exit 1; }
  docker compose version >/dev/null 2>&1 || { echo "ERROR: Docker Compose plugin is required" >&2; exit 1; }
}

p4_prepare_env() {
  if [[ ! -f "${P4_ENV_FILE}" ]]; then
    cp "${P4_ROOT}/deploy/patroni/.env.example" "${P4_ENV_FILE}"
    chmod 600 "${P4_ENV_FILE}"
    echo "Created ${P4_ENV_FILE}; replace the local-only passwords before use."
  fi
  # shellcheck disable=SC1090
  set -a; source "${P4_ENV_FILE}"; set +a
}

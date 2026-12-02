#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

if [[ ! -f "${ROOT_DIR}/deploy/postgres/.env" ]]; then
  cp "${ROOT_DIR}/deploy/postgres/.env.example" "${ROOT_DIR}/deploy/postgres/.env"
  chmod 0600 "${ROOT_DIR}/deploy/postgres/.env"
  echo "Created deploy/postgres/.env. Review local-only credentials before continuing."
  set -a
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/deploy/postgres/.env"
  set +a
fi

command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker CLI is required." >&2; exit 2; }
docker compose version >/dev/null 2>&1 || { echo "ERROR: Docker Compose plugin is required." >&2; exit 2; }

running_services="$(compose ps --status running --services 2>/dev/null || true)"
running_count="$(printf '%s\n' "${running_services}" | sed '/^$/d' | wc -l | tr -d ' ')"
if [[ "${running_count}" == "2" ]] && grep -qx pg-a <<<"${running_services}" && grep -qx pg-b <<<"${running_services}"; then
  echo "Both PostgreSQL Regions are already running; leaving their current roles untouched."
  "${ROOT_DIR}/scripts/postgres/status.sh"
  exit 0
elif [[ "${running_count}" != "0" ]]; then
  echo "ERROR: only part of the PostgreSQL topology is running (${running_services//$'\n'/, })." >&2
  echo "Refusing to start the other Region automatically. Inspect writer ownership and use an explicit single-service start after verification." >&2
  exit 3
fi

# When both containers are stopped, inspect the persistent volume role markers.
# PostgreSQL removes standby.signal on promotion. Two volumes without that file
# are ambiguous/two-primary state; never start both automatically.
volume_role() {
  local volume="$1"
  if ! docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "empty"
    return
  fi
  docker run --rm --network none --entrypoint bash \
    -v "${volume}:/mnt:ro" postgres:18.7-bookworm -ec \
    'if [[ -s /mnt/18/docker/PG_VERSION ]]; then if [[ -f /mnt/18/docker/standby.signal ]]; then echo standby; else echo primary; fi; elif [[ -d /mnt/18/docker ]] && [[ -z "$(find /mnt/18/docker -mindepth 1 -maxdepth 1 -print -quit)" ]]; then echo empty; elif [[ -z "$(find /mnt -mindepth 1 -maxdepth 1 -print -quit)" ]]; then echo empty; else echo invalid; fi'
}

role_a="$(volume_role enterprise-dr-pg-lab-a)"
role_b="$(volume_role enterprise-dr-pg-lab-b)"
echo "Detected stopped volume roles: Region A=${role_a}, Region B=${role_b}"

if [[ "${role_a}" == "empty" && "${role_b}" == "empty" ]]; then
  echo "Fresh lab volumes: starting A first and B will bootstrap from A."
  compose up -d --build pg-a pg-b
elif [[ "${role_a}" == "primary" && "${role_b}" == "standby" ]] || [[ "${role_a}" == "standby" && "${role_b}" == "primary" ]]; then
  echo "One primary and one standby detected: restarting both without changing their persisted roles."
  compose up -d --build pg-a pg-b
else
  echo "ERROR: ambiguous or unsafe persisted role markers (A=${role_a}, B=${role_b})." >&2
  echo "Do not run 'make pg-up'. Verify the authoritative writer and start only the approved Region, or perform a documented re-seed." >&2
  exit 4
fi

echo "Waiting for both PostgreSQL Regions..."
for service in pg-a pg-b; do
  for attempt in $(seq 1 60); do
    if compose exec -T "$service" pg_isready -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" >/dev/null 2>&1; then
      break
    fi
    if [[ "$attempt" -eq 60 ]]; then
      echo "ERROR: ${service} did not become ready." >&2
      compose logs --tail=100 "$service" >&2
      exit 1
    fi
    sleep 2
  done
done

echo "PostgreSQL A/B are accepting connections."
"${ROOT_DIR}/scripts/postgres/status.sh"

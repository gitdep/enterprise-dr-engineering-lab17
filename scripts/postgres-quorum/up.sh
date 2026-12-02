#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

if [[ ! -f "${ROOT_DIR}/deploy/postgres-quorum/.env" ]]; then
  cp "${ROOT_DIR}/deploy/postgres-quorum/.env.example" "${ROOT_DIR}/deploy/postgres-quorum/.env"
  chmod 0600 "${ROOT_DIR}/deploy/postgres-quorum/.env"
  echo "Created deploy/postgres-quorum/.env. Change the local-only credentials before continuing."
  set -a; source "${ROOT_DIR}/deploy/postgres-quorum/.env"; set +a
fi
command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker CLI is required." >&2; exit 2; }
docker compose version >/dev/null 2>&1 || { echo "ERROR: Docker Compose plugin is required." >&2; exit 2; }

running="$(qcompose ps --status running --services 2>/dev/null || true)"
running_count="$(printf '%s\n' "$running" | sed '/^$/d' | wc -l | tr -d ' ')"
if [[ "${running_count}" == "3" ]] && grep -qx pg-a <<<"${running}" && grep -qx pg-b <<<"${running}" && grep -qx pg-c <<<"${running}"; then
  echo "All quorum lab nodes are already running."
  "${ROOT_DIR}/scripts/postgres-quorum/status.sh"
  exit 0
elif [[ "${running_count}" != "0" ]]; then
  echo "ERROR: partial topology is running (${running//$'\n'/, }). Refusing automatic start." >&2
  exit 3
fi

# Fresh bootstrap only. Persisted volumes are deliberately not auto-started:
# after promotion, role markers and timeline state must be inspected first.
for volume in enterprise-dr-pg-quorum-a enterprise-dr-pg-quorum-b enterprise-dr-pg-quorum-c; do
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "ERROR: persisted volume ${volume} exists. Use the documented recovery/start path or make pgq-reset for a disposable lab reset." >&2
    exit 4
  fi
done

qcompose build pg-a pg-b pg-c
qcompose up -d pg-a
qwait_ready pg-a 120
qcompose up -d pg-b pg-c
qwait_ready pg-b 180
qwait_ready pg-c 180
"${ROOT_DIR}/scripts/postgres-quorum/enable-quorum.sh" pg-a
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-a 2 120
"${ROOT_DIR}/scripts/postgres-quorum/status.sh"

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
IFS=$'\t' read -r bootstrap default_topic broker_service <<<"$(p5_region)"
topic="${P5_TOPIC:-$default_topic}"
args=(--bootstrap-servers "$bootstrap" --topic "$topic" \
  --group-id "${P5_GROUP_ID:-dr-ledger-consumer}" \
  --max-messages "${P5_MAX_MESSAGES:-0}" \
  --idle-timeout-sec "${P5_IDLE_TIMEOUT_SEC:-0}" \
  --session-timeout-ms "${P5_SESSION_TIMEOUT_MS:-15000}")
if [[ "${P5_CRASH_AFTER_DB_COMMIT:-0}" == "1" ]]; then
  args+=(--crash-after-db-commit)
fi
p5_compose exec -T kafka-tools python -m app consume "${args[@]}"

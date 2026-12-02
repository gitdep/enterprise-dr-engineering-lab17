#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
if [[ "${CONFIRM_RESET:-}" != "YES" ]]; then
  echo "Refusing to remove Phase 5 Kafka/PostgreSQL volumes. Set CONFIRM_RESET=YES." >&2
  exit 2
fi
p5_compose down -v --remove-orphans
printf 'Removed only Phase 5 Compose resources and named volumes.\n'

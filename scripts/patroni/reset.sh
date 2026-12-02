#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
if [[ "${CONFIRM_RESET:-}" != "YES" ]]; then
  echo "Refusing to remove Phase 4 Patroni/etcd lab volumes." >&2
  echo "Re-run with CONFIRM_RESET=YES make p4-reset. This is destructive." >&2
  exit 2
fi
p4_compose down -v --remove-orphans

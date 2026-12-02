#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
cat <<'WARNING'
DESTRUCTIVE: this removes BOTH local PostgreSQL data volumes for this lab.
It must never be run against production or any non-disposable environment.
WARNING
if [[ "${CONFIRM_RESET:-}" != "YES" ]]; then
  echo "Set CONFIRM_RESET=YES to continue." >&2
  exit 50
fi
compose down -v --remove-orphans

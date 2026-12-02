#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
cat <<'WARNING'
DESTRUCTIVE: this removes ONLY the disposable Phase 3 PostgreSQL quorum lab volumes.
It must never be run against production or any non-disposable environment.
WARNING
if [[ "${CONFIRM_RESET:-}" != "YES" ]]; then
  echo "Set CONFIRM_RESET=YES to continue." >&2
  exit 50
fi
qcompose down -v --remove-orphans
rm -rf "${STATE_DIR}"
echo "Phase 3 local quorum lab volumes and local fencing evidence removed."

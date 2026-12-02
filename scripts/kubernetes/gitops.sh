#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REGION="${1:-all}"
case "$REGION" in
  A|a|region-a) bash "$SCRIPT_DIR/bootstrap-gitops.sh" region-a ;;
  B|b|region-b) bash "$SCRIPT_DIR/bootstrap-gitops.sh" region-b ;;
  all)
    bash "$SCRIPT_DIR/bootstrap-gitops.sh" region-a
    bash "$SCRIPT_DIR/bootstrap-gitops.sh" region-b
    ;;
  *) echo "Usage: $0 [A|B|all]" >&2; exit 2 ;;
esac

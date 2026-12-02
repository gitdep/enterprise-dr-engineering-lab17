#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
source_primary="$(qcurrent_primary)"
if [[ "$source_primary" != "pg-b" ]]; then
  echo "This lab walkthrough expects pg-b to be the current DR primary; found ${source_primary}." >&2
  exit 80
fi
if qcompose ps --status running --services | grep -qx pg-a; then
  echo "ERROR: old primary pg-a must be stopped/fenced before pg_rewind." >&2
  exit 81
fi
qassert_local_fence_evidence "pg-a"
"${ROOT_DIR}/scripts/postgres-quorum/rewind-old-primary.sh" pg-a pg-b
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" pg-b 2 120
"${ROOT_DIR}/scripts/postgres-quorum/lag.sh"
echo "Region A has rejoined Region B as a standby. It is ready for a separately approved failback cutover."

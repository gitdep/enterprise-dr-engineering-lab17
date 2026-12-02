#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
primary="${1:-$(qcurrent_primary)}"
required="${2:-1}"
timeout_seconds="${3:-120}"
[[ "$required" =~ ^[1-9][0-9]*$ ]] || { echo "ERROR: required quorum count must be a positive integer." >&2; exit 2; }
[[ "$timeout_seconds" =~ ^[1-9][0-9]*$ ]] || { echo "ERROR: timeout must be a positive integer." >&2; exit 2; }
for attempt in $(seq 1 "$timeout_seconds"); do
  count="$(qpsql_admin "$primary" -Atqc "SELECT COUNT(*) FROM pg_stat_replication WHERE state='streaming' AND sync_state='quorum'")"
  if (( count >= required )); then
    echo "Quorum ready on ${primary}: ${count} candidate(s), required=${required}."
    exit 0
  fi
  sleep 1
done
echo "ERROR: ${primary} did not reach ${required} quorum candidate(s) within ${timeout_seconds}s." >&2
"${ROOT_DIR}/scripts/postgres-quorum/status.sh" || true
exit 1

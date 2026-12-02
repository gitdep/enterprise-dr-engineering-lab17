#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
source_service="${1:?usage: wait-catchup.sh <source-primary> <target-standby> [timeout]}"
target_service="${2:?usage: wait-catchup.sh <source-primary> <target-standby> [timeout]}"
timeout_seconds="${3:-120}"
qassert_primary "$source_service"
qassert_standby "$target_service"
source_lsn="$(qpsql_admin "$source_service" -Atqc 'SELECT pg_current_wal_flush_lsn()')"
echo "Waiting for ${target_service} replay to reach ${source_service} flush LSN ${source_lsn}..."
qwait_replay_through "$source_service" "$target_service" "$source_lsn" "$timeout_seconds"
echo "${target_service} replay reached ${source_lsn}."

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
target="${1:?usage: rewind-old-primary.sh <stopped-old-primary> <current-primary>}"
source="${2:?usage: rewind-old-primary.sh <stopped-old-primary> <current-primary>}"
qassert_primary "$source"
if qcompose ps --status running --services | grep -qx "$target"; then
  echo "ERROR: target ${target} must be stopped/fenced before pg_rewind." >&2
  exit 60
fi
qassert_local_fence_evidence "$target"

case "$target" in
  pg-a) target_volume=enterprise-dr-pg-quorum-a;;
  pg-b) target_volume=enterprise-dr-pg-quorum-b;;
  *) echo "Unsupported pg_rewind target ${target}." >&2; exit 61;;
esac
running_volume_users="$(docker ps -q --filter "volume=${target_volume}")"
if [[ -n "${running_volume_users}" ]]; then
  echo "ERROR: one or more running Docker containers still mount ${target_volume}; refusing pg_rewind." >&2
  docker ps --filter "volume=${target_volume}" --format 'table {{.ID}}\t{{.Names}}\t{{.Status}}' >&2
  exit 62
fi

case "${target}:${source}" in
  pg-a:pg-b) helper=rewind-a-from-b;;
  pg-b:pg-a) helper=rewind-b-from-a;;
  *) echo "Unsupported pg_rewind pair ${target} <- ${source}." >&2; exit 61;;
esac

echo "Running pg_rewind: ${target} (stopped/fenced old primary) <- ${source} (current primary)."
echo "Verified no running container mounts ${target_volume}; maintenance helper may remove only the stale postmaster.pid left by the fenced container."
qcompose --profile maintenance run --rm --no-deps -e TARGET_FENCED=YES "$helper"
qcompose up -d --no-deps "$target"
qwait_ready "$target" 120
qassert_standby "$target"
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" "$source" "$target" 180
echo "${target} has rejoined ${source} as a standby after pg_rewind."

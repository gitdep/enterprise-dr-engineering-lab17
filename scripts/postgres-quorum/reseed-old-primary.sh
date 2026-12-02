#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
target="${1:?usage: reseed-old-primary.sh <stopped-old-primary> <current-primary>}"
source="${2:?usage: reseed-old-primary.sh <stopped-old-primary> <current-primary>}"
qassert_primary "$source"
if qcompose ps --status running --services | grep -qx "$target"; then
  echo "ERROR: target ${target} must be stopped/fenced before destructive basebackup." >&2
  exit 70
fi
qassert_local_fence_evidence "$target"

case "${target}:${source}" in
  pg-a:pg-b) helper=reseed-a-from-b;;
  pg-b:pg-a) helper=reseed-b-from-a;;
  *) echo "Unsupported re-seed pair ${target} <- ${source}." >&2; exit 71;;
esac

cat <<'WARNING'
DESTRUCTIVE FALLBACK:
This overwrites the stopped target's local lab PGDATA with a fresh base backup.
Use only after pg_rewind has failed or is inapplicable, and only for disposable lab data.
WARNING

qcompose --profile maintenance run --rm --no-deps "$helper"
qcompose up -d --no-deps "$target"
qwait_ready "$target" 120
qassert_standby "$target"
"${ROOT_DIR}/scripts/postgres-quorum/wait-catchup.sh" "$source" "$target" 180
"${ROOT_DIR}/scripts/postgres-quorum/wait-quorum.sh" "$source" 1 120
echo "${target} has been freshly re-seeded from ${source} and is following the current primary."

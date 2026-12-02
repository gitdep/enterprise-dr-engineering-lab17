#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
leader="${P4_LEADER:?Set P4_LEADER to the current Patroni leader name}"
candidate="${P4_CANDIDATE:?Set P4_CANDIDATE to a healthy synchronous standby name}"
runner="${P4_RUNNER:-patroni-a}"
[[ "$leader" != "$candidate" ]] || { echo "Leader and candidate must differ" >&2; exit 2; }
case "$leader:$candidate:$runner" in
  *[!a-zA-Z0-9:_-]*) echo "Invalid node name" >&2; exit 2;;
esac
p4_compose exec -T "$runner" patronictl -c /run/patroni/patroni.yml \
  switchover dr-patroni-lab --leader "$leader" --candidate "$candidate"

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
runner="${P4_RUNNER:-patroni-a}"

# Require all three nodes to be running before enabling strict synchronous writes.
for item in "patroni-a:18008" "patroni-b:18009" "patroni-c:18010"; do
  port="${item##*:}"
  curl -fsS --max-time 3 "http://127.0.0.1:${port}/health" >/dev/null || {
    echo "${item%%:*} is not healthy; start and bootstrap all three nodes first." >&2
    exit 1
  }
done

p4_compose exec -T "$runner" patronictl -c /run/patroni/patroni.yml \
  edit-config dr-patroni-lab \
  --set synchronous_mode=quorum \
  --set synchronous_mode_strict=true \
  --set synchronous_node_count=1 \
  --force

# Wait until at least one streaming synchronous quorum candidate is active.
deadline=$((SECONDS + 120))
while (( SECONDS < deadline )); do
  count="$(p4_compose exec -T -e "PGPASSWORD=${PATRONI_SUPERUSER_PASSWORD}" "$runner" \
    psql -X -h haproxy -p 5432 -U dr_admin -d dr_lab -Atqc \
    "SELECT count(*) FROM pg_stat_replication WHERE state='streaming' AND sync_state='quorum'" 2>/dev/null | tr -d '\r' || true)"
  if [[ "$count" =~ ^[0-9]+$ ]] && (( count >= 1 )); then
    echo "Synchronous policy active: ${count} quorum standby candidate(s)."
    exit 0
  fi
  sleep 2
done

echo "Timed out waiting for a synchronous quorum standby candidate." >&2
exit 1

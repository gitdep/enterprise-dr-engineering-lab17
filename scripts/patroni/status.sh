#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
p4_compose ps
printf '\n=== Patroni member role endpoints ===\n'
for item in "patroni-a:18008" "patroni-b:18009" "patroni-c:18010"; do
  name="${item%%:*}"; port="${item##*:}"
  printf '%-12s ' "${name}"
  if curl -fsS --max-time 2 "http://127.0.0.1:${port}/primary" >/dev/null 2>&1; then
    echo "PRIMARY"
  elif curl -fsS --max-time 2 "http://127.0.0.1:${port}/replica" >/dev/null 2>&1; then
    echo "REPLICA"
  elif curl -fsS --max-time 2 "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
    echo "HEALTHY (role endpoint not matched)"
  else
    echo "UNAVAILABLE"
  fi
done
printf '\n=== Patroni cluster view (from patroni-a, if running) ===\n'
p4_compose exec -T patroni-a patronictl -c /run/patroni/patroni.yml list 2>/dev/null || true
printf '\n=== HAProxy stats ===\n'
curl -fsS --max-time 3 http://127.0.0.1:18404/stats 2>/dev/null | grep -E 'patroni-(a|b|c)|postgres_rw' | head -20 || true

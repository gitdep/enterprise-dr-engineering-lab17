#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_commands kubectl curl
p6l_require_cluster
for region in region-a region-b; do
  port="$(p6l_port "$region")"
  expected="$( [[ "$region" == region-a ]] && printf REGION_A || printf REGION_B )"
  p6l_kubectl -n "$region" rollout status deployment/region-web --timeout=120s
  body="$(curl --fail --silent --show-error --max-time 5 "http://127.0.0.1:${port}/")" || p6l_die "$region endpoint on port $port is unavailable."
  grep -q "$expected" <<<"$body" || p6l_die "$region returned unexpected HTTP marker."
  printf 'PASS %-8s http://127.0.0.1:%s (%s)\n' "$region" "$port" "$expected"
done

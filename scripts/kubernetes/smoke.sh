#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_commands curl kubectl

for region in region-a region-b; do
  kubeconfig="$(p6_kubeconfig "$region")"
  [[ -s "$kubeconfig" ]] || p6_die "Missing kubeconfig for $region. Run make p6-up."
  port="$(p6_host_port "$region")"
  expected="$( [[ "$region" == "region-a" ]] && printf 'REGION_A' || printf 'REGION_B' )"
  p6_kubectl "$region" -n dr-demo rollout status deployment/region-web --timeout=120s
  body="$(curl --fail --silent --show-error --max-time 5 "http://127.0.0.1:${port}/")" || p6_die "$region endpoint on 127.0.0.1:${port} is not reachable."
  if ! grep -q "$expected" <<<"$body"; then
    p6_die "$region endpoint returned unexpected content; expected marker $expected."
  fi
  printf 'PASS %-8s http://127.0.0.1:%s (%s)\n' "$region" "$port" "$expected"
done

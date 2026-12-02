#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_commands kubectl curl
p6l_require_cluster
REGION="$(p6l_region "${1:-B}")"
APP="$(p6l_app "$REGION")"
sync="$(p6l_kubectl -n argocd get application "$APP" -o jsonpath='{.status.sync.status}' 2>/dev/null || true)"
health="$(p6l_kubectl -n argocd get application "$APP" -o jsonpath='{.status.health.status}' 2>/dev/null || true)"
[[ "$sync" == Synced ]] || p6l_die "$APP sync status is '$sync', not Synced."
[[ "$health" == Healthy ]] || p6l_die "$APP health status is '$health', not Healthy."
available="$(p6l_kubectl -n "$REGION" get deployment region-web -o jsonpath='{.status.availableReplicas}' 2>/dev/null || true)"
[[ "${available:-0}" =~ ^[0-9]+$ && "$available" -ge 1 ]] || p6l_die "$REGION has no available app replica."
port="$(p6l_port "$REGION")"
body="$(curl --fail --silent --show-error --max-time 5 "http://127.0.0.1:${port}/")" || p6l_die "$REGION endpoint is unavailable."
expected="$( [[ "$REGION" == region-a ]] && printf REGION_A || printf REGION_B )"
grep -q "$expected" <<<"$body" || p6l_die "$REGION response marker mismatch."
cat <<SUMMARY
LOCAL-LITE READINESS PASS: $REGION
  Argo CD sync: $sync
  Argo CD health: $health
  Available replicas: $available
  HTTP endpoint: http://127.0.0.1:${port}/

This validates a logical region namespace in one Kubernetes cluster. It is not
independent-cluster or physical-region DR, and it does not switch global traffic.
SUMMARY

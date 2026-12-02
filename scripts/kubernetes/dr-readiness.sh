#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_commands kubectl curl
REGION="$(p6_region_normalize "${1:-B}")"
APP_NAME="dr-${REGION}"
KUBECONFIG="$(p6_kubeconfig "$REGION")"
[[ -s "$KUBECONFIG" ]] || p6_die "Missing kubeconfig for $REGION."

sync_status="$(kubectl --kubeconfig "$KUBECONFIG" -n argocd get application "$APP_NAME" -o jsonpath='{.status.sync.status}' 2>/dev/null || true)"
health_status="$(kubectl --kubeconfig "$KUBECONFIG" -n argocd get application "$APP_NAME" -o jsonpath='{.status.health.status}' 2>/dev/null || true)"
[[ "$sync_status" == "Synced" ]] || p6_die "$APP_NAME sync status is '$sync_status', not Synced."
[[ "$health_status" == "Healthy" ]] || p6_die "$APP_NAME health status is '$health_status', not Healthy."

available="$(kubectl --kubeconfig "$KUBECONFIG" -n dr-demo get deployment region-web -o jsonpath='{.status.availableReplicas}' 2>/dev/null || true)"
[[ "${available:-0}" =~ ^[0-9]+$ && "$available" -ge 1 ]] || p6_die "$REGION has no available region-web replica."
port="$(p6_host_port "$REGION")"
body="$(curl --fail --silent --show-error --max-time 5 "http://127.0.0.1:${port}/")" || p6_die "$REGION NodePort endpoint is unavailable."
expected="$( [[ "$REGION" == "region-a" ]] && printf 'REGION_A' || printf 'REGION_B' )"
grep -q "$expected" <<<"$body" || p6_die "$REGION endpoint marker mismatch."

cat <<SUMMARY
DR READINESS PASS: $REGION
  Argo CD sync:       $sync_status
  Argo CD health:     $health_status
  Available replicas: $available
  HTTP endpoint:      http://127.0.0.1:${port}/

This is a readiness gate only. It does not change DNS, a global load balancer,
Kafka producer ownership, database writer authority or payment-provider routing.
SUMMARY

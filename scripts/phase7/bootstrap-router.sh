#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
KUBECONFIG_PATH="${KUBECONFIG:-$ROOT/infra/terraform/local-lite/kubeconfig-local}"
command -v kubectl >/dev/null 2>&1 || { echo 'ERROR: kubectl is required.' >&2; exit 1; }
[[ -s "$KUBECONFIG_PATH" ]] || { echo "ERROR: kubeconfig not found: $KUBECONFIG_PATH. Run make p6-up first." >&2; exit 1; }
k() { kubectl --kubeconfig "$KUBECONFIG_PATH" "$@"; }
k get nodes >/dev/null
echo '[p7] Applying the reproducible NGINX DR Router resources...'
k apply -f "$ROOT/deploy/phase7/router.yaml"
echo '[p7] Waiting for Router Deployment...'
k -n dr-traffic rollout status deployment/dr-router --timeout=120s
k -n dr-traffic exec deployment/dr-router -c nginx -- nginx -t
k -n dr-traffic exec deployment/dr-router -c nginx -- wget -qO- http://127.0.0.1:8080/healthz | grep -q '^ok$'
k -n dr-traffic exec deployment/dr-router -c nginx -- wget -qO- http://127.0.0.1:8080/router-status | grep -q '^REGION_A$'
echo '[p7] PASS: Router is deployed, configuration is valid, and /healthz plus /router-status are ready.'
echo '[p7] Initial upstream is Region A. The controller will verify this against its policy.'

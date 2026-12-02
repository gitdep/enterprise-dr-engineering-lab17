#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_commands kubectl
REGION="$(p6_region_normalize "${1:-A}")"
KUBECONFIG="$(p6_kubeconfig "$REGION")"
[[ -s "$KUBECONFIG" ]] || p6_die "Missing kubeconfig for $REGION. Run make p6-up first."
p6_info "Forwarding Argo CD UI for $REGION to https://127.0.0.1:8088 (Ctrl-C to stop)"
p6_info "Retrieve the initial admin password in another terminal using the command in docs/kubernetes-multiregion/README.md."
kubectl --kubeconfig "$KUBECONFIG" -n argocd port-forward svc/argocd-server 8088:443

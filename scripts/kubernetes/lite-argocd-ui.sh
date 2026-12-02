#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_commands kubectl
p6l_require_cluster
p6l_info "Forwarding the single Argo CD UI to https://127.0.0.1:8088 (Ctrl-C to stop)"
p6l_info "Retrieve the initial admin password from the argocd-initial-admin-secret in namespace argocd."
p6l_kubectl -n argocd port-forward svc/argocd-server 8088:443

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_commands kubectl
p6l_require_cluster

echo '==================== local kind cluster ===================='
p6l_kubectl get nodes -o wide
echo
echo '==================== Argo CD applications ==================='
p6l_kubectl -n argocd get applications.argoproj.io -o wide 2>/dev/null || echo 'Argo CD not bootstrapped yet'
for region in region-a region-b; do
  echo
  echo "==================== $region ===================="
  p6l_kubectl -n "$region" get deploy,pods,svc -o wide 2>/dev/null || echo 'Application not synced yet'
done

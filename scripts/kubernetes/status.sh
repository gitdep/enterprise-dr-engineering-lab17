#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p6_require_commands kubectl

for region in region-a region-b; do
  echo
  echo "==================== $region ===================="
  kubeconfig="$(p6_kubeconfig "$region")"
  if [[ ! -s "$kubeconfig" ]]; then
    echo "Kubeconfig missing: $kubeconfig"
    continue
  fi
  kubectl --kubeconfig "$kubeconfig" get nodes -o wide || true
  echo "--- Argo CD applications ---"
  kubectl --kubeconfig "$kubeconfig" -n argocd get applications.argoproj.io -o wide 2>/dev/null || echo "Argo CD not bootstrapped yet"
  echo "--- application workloads ---"
  kubectl --kubeconfig "$kubeconfig" -n dr-demo get deploy,pods,svc -o wide 2>/dev/null || echo "Application not synced yet"
done

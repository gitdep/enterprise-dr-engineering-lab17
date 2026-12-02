#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lite-lib.sh"
p6l_require_docker
p6l_require_commands terraform kubectl

p6l_info "Provisioning one lightweight kind cluster (one control-plane node, no worker)"
terraform -chdir="$P6_LITE_TF_DIR" init -upgrade -input=false
terraform -chdir="$P6_LITE_TF_DIR" apply -parallelism=1

p6l_info "Making the single local node schedulable for both regional namespaces"
for attempt in $(seq 1 30); do
  if kubectl --kubeconfig "$P6_LITE_KUBECONFIG" get nodes >/dev/null 2>&1; then break; fi
  sleep 2
done
p6l_require_cluster
kubectl --kubeconfig "$P6_LITE_KUBECONFIG" taint nodes --all node-role.kubernetes.io/control-plane- >/dev/null 2>&1 || true
kubectl --kubeconfig "$P6_LITE_KUBECONFIG" wait --for=condition=Ready nodes --all --timeout=120s
p6l_info "Local-lite cluster is ready. Region A/B will be separate namespaces in this one cluster."

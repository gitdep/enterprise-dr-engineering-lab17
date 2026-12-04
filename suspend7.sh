echo "===== SECOND KIND CLUSTER HEALTH ====="

KUBECONFIG="$HOME/.kube/config" \
kubectl --context kind-kind get nodes -o wide

KUBECONFIG="$HOME/.kube/config" \
kubectl --context kind-kind get namespaces

echo
echo "===== DR CLUSTER HEALTH ====="

KUBECONFIG="$PWD/infra/terraform/local-lite/kubeconfig-local" \
kubectl --context kind-dr-local get nodes -o wide

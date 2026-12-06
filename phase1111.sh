echo "========== TEMP KUBECONFIG FOR KIND =========="

tmp_kubeconfig="$(mktemp)"
trap 'rm -f "$tmp_kubeconfig"' EXIT

kind export kubeconfig \
  --name kind \
  --kubeconfig "$tmp_kubeconfig"

echo "========== KIND CONTEXT =========="
kubectl --kubeconfig "$tmp_kubeconfig" config get-contexts

echo "========== KIND NODES =========="
kubectl --kubeconfig "$tmp_kubeconfig" get nodes -o wide

echo "========== KIND PODS =========="
kubectl --kubeconfig "$tmp_kubeconfig" get pods -A -o wide

echo "========== KIND DEPLOYMENTS =========="
kubectl --kubeconfig "$tmp_kubeconfig" get deployments -A

echo "========== KIND SERVICES =========="
kubectl --kubeconfig "$tmp_kubeconfig" get services -A

echo "========== KIND ARGO APPLICATIONS =========="
kubectl --kubeconfig "$tmp_kubeconfig" get applications -A

echo "========== INSPECTION COMPLETE =========="

tmp_kubeconfig="$(mktemp)"
trap 'rm -f "$tmp_kubeconfig"' EXIT

kind export kubeconfig \
  --name kind \
  --kubeconfig "$tmp_kubeconfig"

echo "========== STATEFULSETS =========="
kubectl --kubeconfig "$tmp_kubeconfig" \
  get statefulsets -A -o wide

echo "========== PVC =========="
kubectl --kubeconfig "$tmp_kubeconfig" \
  get pvc -A -o wide

echo "========== PV =========="
kubectl --kubeconfig "$tmp_kubeconfig" \
  get pv -o wide

echo "========== STORAGE CLASSES =========="
kubectl --kubeconfig "$tmp_kubeconfig" \
  get storageclass

echo "========== POSTGRES POD VOLUMES =========="
kubectl --kubeconfig "$tmp_kubeconfig" \
  get pod postgres-0 -n sre-runtime \
  -o jsonpath='{range .spec.volumes[*]}{.name}{" => "}{.persistentVolumeClaim.claimName}{" "}{.hostPath.path}{"\n"}{end}'

echo "========== REDPANDA POD VOLUMES =========="
kubectl --kubeconfig "$tmp_kubeconfig" \
  get pod redpanda-0 -n sre-runtime \
  -o jsonpath='{range .spec.volumes[*]}{.name}{" => "}{.persistentVolumeClaim.claimName}{" "}{.hostPath.path}{"\n"}{end}'

echo "========== KIND CONTAINER MOUNTS =========="
docker inspect kind-control-plane \
  --format '{{json .Mounts}}'

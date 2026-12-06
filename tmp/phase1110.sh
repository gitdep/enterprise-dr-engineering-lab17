echo "========== DR-LOCAL WORKLOADS =========="

kubectl --context kind-dr-local get pods -A -o wide
kubectl --context kind-dr-local get deployments -A
kubectl --context kind-dr-local get services -A

echo "========== KIND CLUSTER WORKLOADS =========="

kubectl --context kind-kind get nodes -o wide
kubectl --context kind-kind get pods -A -o wide
kubectl --context kind-kind get deployments -A
kubectl --context kind-kind get services -A

echo "========== KIND CLUSTER LABELS =========="

docker inspect kind-control-plane \
  --format '{{json .Config.Labels}}'

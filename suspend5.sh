
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== KIND CLUSTERS ====="
kind get clusters

echo
echo "===== KUBECONFIG ENVIRONMENT ====="
echo "KUBECONFIG=${KUBECONFIG:-<unset>}"
echo "DEFAULT CONFIG:"
ls -lh ~/.kube/config 2>/dev/null

echo
echo "===== AVAILABLE KUBECTL CONTEXTS ====="
kubectl config get-contexts -o name

echo
echo "===== DR-LOCAL PODS ====="
kubectl --context kind-dr-local get pods -A -o wide

echo
echo "===== DR-LOCAL WORKLOADS ====="
kubectl --context kind-dr-local \
  get deployments,statefulsets,daemonsets,jobs,cronjobs -A

echo
echo "===== DR-LOCAL ARGO APPLICATIONS ====="
kubectl --context kind-dr-local \
  get applications.argoproj.io -n argocd

echo
echo "===== CURRENT DR STATUS ====="
make p7x-status


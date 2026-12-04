cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== DEFAULT KUBECONFIG ====="
KUBECONFIG="$HOME/.kube/config" kubectl config get-contexts

echo
echo "===== DEFAULT CONFIG CLUSTERS ====="
KUBECONFIG="$HOME/.kube/config" kubectl config get-clusters

echo
echo "===== PROJECT KUBECONFIG ====="
KUBECONFIG="$PWD/infra/terraform/local-lite/kubeconfig-local" \
kubectl config get-contexts

echo
echo "===== KIND CLUSTER IDENTITY ====="
kind get clusters

echo
echo "===== SECOND CLUSTER NODE ====="
docker inspect --format \
'{{.Name}} {{.State.Status}} {{.HostConfig.RestartPolicy.Name}}' \
kind-control-plane

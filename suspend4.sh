cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== KIND NODE IDENTITY ====="

for c in dr-local-control-plane kind-control-plane
do
  docker inspect --format \
'name={{.Name}} cluster={{index .Config.Labels "io.x-k8s.kind.cluster"}} role={{index .Config.Labels "io.x-k8s.kind.role"}} status={{.State.Status}} restart={{.HostConfig.RestartPolicy.Name}}' \
  "$c"
done

echo
echo "===== KUBERNETES CONTEXTS ====="
kubectl config get-contexts

echo
echo "===== DR-LOCAL NAMESPACES ====="
kubectl --context kind-dr-local get namespaces

echo
echo "===== KIND NAMESPACES ====="
kubectl --context kind-kind get namespaces

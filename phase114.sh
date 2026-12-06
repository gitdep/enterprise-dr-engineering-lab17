echo "========== KIND CLUSTERS =========="
kind get clusters

echo "========== KUBERNETES CONTEXT =========="
kubectl config current-context

echo "========== KUBERNETES NODES =========="
kubectl get nodes -o wide

echo "========== KUBERNETES NAMESPACES =========="
kubectl get namespaces

echo "========== ARGO CD APPLICATIONS =========="
kubectl get applications.argoproj.io -A -o wide 2>/dev/null || true

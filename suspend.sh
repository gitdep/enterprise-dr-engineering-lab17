
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== COMPOSE PROJECTS ====="
docker compose ls --all

echo
echo "===== ALL CONTAINERS ====="
docker ps -a --format \
'table {{.Names}}\t{{.Status}}\t{{.Label "com.docker.compose.project"}}\t{{.Label "com.docker.compose.service"}}'

echo
echo "===== DOCKER VOLUMES ====="
docker volume ls

echo
echo "===== KIND CLUSTERS ====="
kind get clusters

echo
echo "===== KUBERNETES NODES ====="
kubectl --context kind-dr-local get nodes -o wide

echo
echo "===== COMPOSE FILES ====="
find . -maxdepth 4 \
  \( -name 'compose.yaml' -o -name 'compose.yml' -o -name 'docker-compose.yml' \) \
  -type f -print | sort

echo
echo "===== RESTART POLICY CONFIGURATION ====="
grep -Rn 'restart:' \
  deploy --include='*.yaml' --include='*.yml' 2>/dev/null


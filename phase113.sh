echo "========== COMPOSE PROJECTS =========="
docker compose ls

echo "========== RUNNING CONTAINERS =========="
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'

echo "========== DOCKER NETWORKS =========="
docker network ls

echo "========== DOCKER VOLUMES =========="
docker volume ls

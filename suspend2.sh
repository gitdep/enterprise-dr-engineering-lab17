
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== CONTAINER RESTART POLICY ====="

for c in \
  enterprise-dr-pg-lab-pg-a-1 \
  enterprise-dr-pg-lab-pg-b-1 \
  dr-kafka-a \
  dr-kafka-b \
  dr-kafka-mm2 \
  dr-kafka-tools \
  dr-kafka-ledger-db \
  dr-local-control-plane \
  kind-control-plane
do
  docker inspect --format \
'{{.Name}} | status={{.State.Status}} | restart={{.HostConfig.RestartPolicy.Name}} | restart_count={{.RestartCount}}' \
  "$c"
done

echo
echo "===== CONTAINER VOLUME MAPPING ====="

for c in \
  enterprise-dr-pg-lab-pg-a-1 \
  enterprise-dr-pg-lab-pg-b-1 \
  dr-kafka-a \
  dr-kafka-b \
  dr-kafka-mm2 \
  dr-kafka-tools \
  dr-kafka-ledger-db \
  dr-local-control-plane \
  kind-control-plane
do
  echo "--- $c ---"
  docker inspect --format \
'{{range .Mounts}}{{printf "type=%s name=%s source=%s destination=%s\n" .Type .Name .Source .Destination}}{{end}}' \
  "$c"
done

echo
echo "===== POSTGRES COMPOSE SERVICES ====="
docker compose -f deploy/postgres/compose.yaml config --services

echo
echo "===== KAFKA COMPOSE SERVICES ====="
docker compose -f deploy/kafka/compose.yaml config --services

echo
echo "===== COMPOSE CONTAINER STATUS ====="
docker compose -f deploy/postgres/compose.yaml ps --all
docker compose -f deploy/kafka/compose.yaml ps --all


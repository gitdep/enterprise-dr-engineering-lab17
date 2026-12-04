cd ~/Downloads/enterprise-dr-engineering-lab17

# 1. Start PostgreSQL A/B
docker compose -f deploy/postgres/compose.yaml start

# 2. Start Kafka brokers và Ledger DB
docker compose -f deploy/kafka/compose.yaml start \
  ledger-db kafka-a kafka-b

# 3. Kiểm tra các service đã healthy
docker compose -f deploy/postgres/compose.yaml ps
docker compose -f deploy/kafka/compose.yaml ps

# 4. Start MM2 và Kafka Tools
docker compose -f deploy/kafka/compose.yaml start mm2 kafka-tools

# 5. Start Kubernetes clusters
docker start dr-local-control-plane kind-control-plane

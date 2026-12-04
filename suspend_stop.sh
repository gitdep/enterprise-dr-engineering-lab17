cd ~/Downloads/enterprise-dr-engineering-lab17

# Stop Kafka và các thành phần phụ thuộc
docker compose -f deploy/kafka/compose.yaml stop -t 60

# Stop PostgreSQL A/B
docker compose -f deploy/postgres/compose.yaml stop -t 60

# Stop hai Kind clusters
docker stop -t 60 dr-local-control-plane kind-control-plane

cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== REGION B TOPICS ====="
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-b:9092 \
  --list |
  grep -E '^(dr\.events\.replication-probe|A\.dr\.events\.replication-probe|B\.dr\.events\.replication-probe)$' || true

echo
echo "===== REGION A TOPICS ====="
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-a:9092 \
  --list |
  grep -E '^(dr\.events\.replication-probe|A\.dr\.events\.replication-probe|B\.dr\.events\.replication-probe)$' || true

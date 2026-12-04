echo "===== A: CANONICAL PROBE TOPIC ====="

docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-a:9092 \
  --describe \
  --topic dr.events.replication-probe

echo
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-configs.sh \
  --bootstrap-server kafka-a:9092 \
  --entity-type topics \
  --entity-name dr.events.replication-probe \
  --describe

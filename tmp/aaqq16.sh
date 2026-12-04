echo "===== B: OLD REMOTE PROBE TOPIC ====="

docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-b:9092 \
  --describe \
  --topic A.dr.events.replication-probe

echo
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-configs.sh \
  --bootstrap-server kafka-b:9092 \
  --entity-type topics \
  --entity-name A.dr.events.replication-probe \
  --describe

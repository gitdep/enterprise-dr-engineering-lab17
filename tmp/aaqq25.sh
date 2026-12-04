echo "===== KAFKA B CONSUMER GROUP ====="

docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka-b:9092 \
  --describe \
  --group dr-p7x-integrated-ledger

echo
echo "===== KAFKA A CONSUMER GROUP ====="

docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka-a:9092 \
  --describe \
  --group dr-p7x-integrated-ledger

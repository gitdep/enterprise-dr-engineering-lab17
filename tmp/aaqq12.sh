echo "===== INTEGRATED GROUP: KAFKA B ====="

docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka-b:9092 \
  --describe \
  --group dr-p7x-integrated-ledger

echo
echo "===== INTEGRATED GROUP: KAFKA A ====="

docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka-a:9092 \
  --describe \
  --group dr-p7x-integrated-ledger

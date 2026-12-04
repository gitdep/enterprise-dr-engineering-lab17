echo "===== A: SOURCE PAYMENT OFFSETS ====="
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-get-offsets.sh \
  --bootstrap-server kafka-a:9092 \
  --topic dr.events.payments \
  --time -1

echo
echo "===== B: MIRRORED PAYMENT OFFSETS ====="
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-get-offsets.sh \
  --bootstrap-server kafka-b:9092 \
  --topic A.dr.events.payments \
  --time -1

echo
echo "===== A: SOURCE PROBE OFFSETS ====="
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-get-offsets.sh \
  --bootstrap-server kafka-a:9092 \
  --topic dr.events.replication-probe \
  --time -1

echo
echo "===== B: MIRRORED PROBE OFFSETS ====="
docker exec dr-kafka-b \
  /opt/kafka/bin/kafka-get-offsets.sh \
  --bootstrap-server kafka-b:9092 \
  --topic A.dr.events.replication-probe \
  --time -1

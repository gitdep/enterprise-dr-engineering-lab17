docker exec dr-kafka-b sh -lc '
echo "===== KAFKA VERSION ====="
find / -type f -name "kafka-consumer-groups.sh" \
  -print 2>/dev/null | head -5

echo
echo "===== BROKER PROCESS ====="
ps aux | grep -E "[k]afka.Kafka"
'

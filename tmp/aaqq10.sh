cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/kafka/lib.sh

echo "===== SEARCH KAFKA-TOOLS ====="
p5_compose exec -T kafka-tools sh -lc '
find / -type f -name "kafka-consumer-groups.sh" \
  -print 2>/dev/null | head -20
'

echo
echo "===== SEARCH KAFKA-BROKER-B ====="
docker exec dr-kafka-b sh -lc '
find / -type f -name "kafka-consumer-groups.sh" \
  -print 2>/dev/null | head -20
'

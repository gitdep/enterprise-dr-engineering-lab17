for broker in kafka-b:9092 kafka-a:9092; do
  echo
  echo "===== INTEGRATED GROUP: $broker ====="

  p5_compose exec -T kafka-tools \
    /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server "$broker" \
    --describe \
    --group dr-p7x-integrated-ledger
done

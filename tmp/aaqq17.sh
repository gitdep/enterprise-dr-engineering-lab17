echo "===== KAFKA TOPIC INITIALIZERS ====="

grep -RniE \
  'dr.events.replication-probe|kafka-topics.*create|--create' \
  scripts/kafka deploy/kafka 2>/dev/null || true

echo
echo "===== KAFKA SCRIPT FILES ====="

find scripts/kafka -maxdepth 3 -type f -print | sort

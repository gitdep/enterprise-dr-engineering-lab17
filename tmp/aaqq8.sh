cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/kafka/lib.sh

echo "===== KAFKA CLI LOCATION ====="

p5_compose exec -T kafka-tools sh -lc '
  echo "PATH=$PATH"
  ls -l /opt/kafka/bin/kafka-consumer-groups.sh 2>/dev/null || true
  command -v kafka-consumer-groups.sh || true
'

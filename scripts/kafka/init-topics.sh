#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-a:9092 --create --if-not-exists \
  --topic dr.events.payments --partitions 6 --replication-factor 1 \
  --config cleanup.policy=delete --config retention.ms=604800000
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-a:9092 --create --if-not-exists \
  --topic dr.events.replication-probe --partitions 6 --replication-factor 1 \
  --config cleanup.policy=delete --config retention.ms=604800000
printf 'Created/verified Region A topic dr.events.payments.\n'
printf 'Created/verified Region A topic dr.events.replication-probe for Phase 5A telemetry.\n'
printf 'MirrorMaker 2 will create A.dr.events.payments and A.dr.events.replication-probe in Region B after records are produced.\n'

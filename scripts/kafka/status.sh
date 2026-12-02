#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
p5_compose ps
printf '\n--- Region A topics ---\n'
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka-a:9092 --list || true
printf '\n--- Region B topics ---\n'
p5_compose exec -T kafka-b /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka-b:9092 --list || true
printf '\n--- Region A consumer group ---\n'
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka-a:9092 --describe --group dr-ledger-consumer || true
printf '\n--- Region B consumer group ---\n'
p5_compose exec -T kafka-b /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka-b:9092 --describe --group dr-ledger-consumer || true
printf '\n--- MirrorMaker 2 recent logs ---\n'
p5_compose logs --tail=30 mm2 || true

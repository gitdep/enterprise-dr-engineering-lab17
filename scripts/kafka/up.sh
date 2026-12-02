#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
p5_compose up -d --build

ready=0
for attempt in $(seq 1 90); do
  if p5_compose exec -T kafka-a /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka-a:9092 >/dev/null 2>&1 \
    && p5_compose exec -T kafka-b /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka-b:9092 >/dev/null 2>&1 \
    && p5_compose exec -T ledger-db pg_isready -U dr_admin -d dr_lab >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 2
done

if [[ "$ready" != "1" ]]; then
  echo "ERROR: Kafka A/B and PostgreSQL did not become ready within 180 seconds" >&2
  p5_compose ps
  p5_compose logs --tail=80 kafka-a kafka-b ledger-db mm2 || true
  exit 1
fi

printf '\nPhase 5 brokers and PostgreSQL are ready. Next: make p5-status, then make p5-init.\n'

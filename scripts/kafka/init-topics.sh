#!/usr/bin/env bash
set -Eeuo pipefail

source "$(dirname "$0")/lib.sh"

p5_require_docker
p5_ensure_env

create_canonical_topics() {
  local service="$1"
  local bootstrap="$2"
  local region="$3"
  local topic

  for topic in dr.events.payments dr.events.replication-probe; do
    p5_compose exec -T "$service" \
      /opt/kafka/bin/kafka-topics.sh \
      --bootstrap-server "$bootstrap" \
      --create --if-not-exists \
      --topic "$topic" \
      --partitions 6 \
      --replication-factor 1 \
      --config min.insync.replicas=1 \
      --config cleanup.policy=delete \
      --config retention.ms=604800000

    printf 'Created/verified Region %s canonical topic %s.\n' \
      "$region" "$topic"
  done
}

create_canonical_topics kafka-a kafka-a:9092 A
create_canonical_topics kafka-b kafka-b:9092 B

printf '\n'
printf 'Canonical topics are initialized in both regions.\n'
printf 'MM2 manages A.dr.events.* in B during A_TO_B replication.\n'
printf 'MM2 manages B.dr.events.* in A during B_TO_A replication.\n'

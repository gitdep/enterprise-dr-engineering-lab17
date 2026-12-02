#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env

cat <<'WARN'
WARNING: p5-test is destructive to the Phase 5 lab only. It deletes the named
Phase 5 Kafka A, Kafka B and ledger database volumes before creating fresh data.
Do not point this project at a non-disposable Docker context.
WARN

p5_compose down -v --remove-orphans
p5_compose up -d --build

for attempt in $(seq 1 90); do
  if p5_compose exec -T kafka-a /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka-a:9092 >/dev/null 2>&1 \
    && p5_compose exec -T kafka-b /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka-b:9092 >/dev/null 2>&1 \
    && p5_compose exec -T ledger-db pg_isready -U dr_admin -d dr_lab >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" == 90 ]]; then echo "ERROR: Phase 5 services did not become ready" >&2; p5_compose ps; exit 1; fi
  sleep 2
done

"$ROOT_DIR/scripts/kafka/init-topics.sh"
P5_COUNT=3 bash "$ROOT_DIR/scripts/kafka/write-event.sh"

# Fault injection: commit the first event to PostgreSQL, then exit before
# committing its Kafka offset. A restart must redeliver it and dedupe the DB effect.
set +e
p5_compose exec -T kafka-tools python -m app consume \
  --bootstrap-servers kafka-a:9092 --topic dr.events.payments \
  --group-id dr-ledger-consumer --max-messages 1 --session-timeout-ms 6000 --crash-after-db-commit
fault_rc=$?
set -e
if [[ "$fault_rc" != 86 ]]; then
  echo "ERROR: expected injected exit code 86, received $fault_rc" >&2
  exit 1
fi

p5_compose exec -T kafka-tools python -m app consume \
  --bootstrap-servers kafka-a:9092 --topic dr.events.payments \
  --group-id dr-ledger-consumer --max-messages 3 --idle-timeout-sec 20

verify_output="$(p5_compose exec -T kafka-tools python -m app verify)"
printf '%s\n' "$verify_output"
grep -q '^processed_events=3$' <<<"$verify_output"
grep -q '^payment_effects=3$' <<<"$verify_output"
grep -Eq '^duplicate_noop_attempts=[1-9][0-9]*$' <<<"$verify_output"

# Wait for MM2 to create and populate the remote topic on Region B.
for attempt in $(seq 1 90); do
  if p5_compose exec -T kafka-b /opt/kafka/bin/kafka-topics.sh \
      --bootstrap-server kafka-b:9092 --describe --topic A.dr.events.payments >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" == 90 ]]; then
    echo "ERROR: MirrorMaker did not create A.dr.events.payments in Region B" >&2
    p5_compose logs --tail=100 mm2
    exit 1
  fi
  sleep 2
done

# Verify MM2 has translated and synced the recovery group's committed offsets.
# The checkpoint connector only writes offsets while the group is inactive in B.
for attempt in $(seq 1 90); do
  group_state="$(p5_compose exec -T kafka-b /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka-b:9092 --describe --group dr-ledger-consumer 2>/dev/null || true)"
  if grep -q 'A.dr.events.payments' <<<"$group_state"; then
    break
  fi
  if [[ "$attempt" == 90 ]]; then
    echo "ERROR: MirrorMaker did not sync the consumer group offset to Region B" >&2
    p5_compose logs --tail=100 mm2
    printf '%s\n' "$group_state"
    exit 1
  fi
  sleep 2
done

# Verify the target cluster can read every mirrored event.
mirrored="$(p5_compose exec -T kafka-b /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka-b:9092 --topic A.dr.events.payments \
  --from-beginning --max-messages 3 --timeout-ms 30000 2>/dev/null | wc -l | tr -d ' ')"
if [[ "$mirrored" -lt 3 ]]; then
  echo "ERROR: expected at least 3 replicated records in Region B, got $mirrored" >&2
  exit 1
fi

printf '\nPASS: Kafka A->B MirrorMaker replication, at-least-once delivery,\n'
printf '      PostgreSQL idempotent effect, crash-window redelivery and target replay verified.\n'

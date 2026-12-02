#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

p5_require_docker
p5_ensure_env

run_id="${P5B_RUN_ID:-p5b-$(date -u +%Y%m%dT%H%M%SZ)-$$}"
amount_minor="${P5B_AMOUNT_MINOR:-12500}"
currency="${P5B_CURRENCY:-VND}"
account_id="${P5B_ACCOUNT_ID:-p5b-crash-recovery}"

topic="dr.events.consumer-crash.${run_id}"
group_id="dr-ledger-crash-${run_id}"
idempotency_key="p5b-${run_id}"

if [[ ! "$run_id" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,48}$ ]]; then
  echo "ERROR: P5B_RUN_ID must be 1-49 safe characters (letters, digits, dot, underscore, hyphen)" >&2
  exit 2
fi
if ! python3 - "$amount_minor" <<'PY'
import sys
try:
    value = int(sys.argv[1])
except ValueError:
    raise SystemExit(1)
raise SystemExit(0 if 0 < value <= 2**63 - 1 else 1)
PY
then
  echo "ERROR: P5B_AMOUNT_MINOR must be a positive signed BIGINT value" >&2
  exit 2
fi
if [[ ! "$currency" =~ ^[A-Z]{3}$ ]]; then
  echo "ERROR: P5B_CURRENCY must be a three-letter uppercase code" >&2
  exit 2
fi

out_dir="$ROOT_DIR/.dr-kafka/phase5b"
mkdir -p "$out_dir"
report_file="$out_dir/${run_id}.report.json"
first_log="$out_dir/${run_id}.first-consumer.log"
replay_log="$out_dir/${run_id}.redelivery-consumer.log"

# Require a running local lab. This exercise never resets or deletes volumes.
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-broker-api-versions.sh \
  --bootstrap-server kafka-a:9092 >/dev/null
p5_compose exec -T ledger-db pg_isready -U dr_admin -d dr_lab >/dev/null
p5_compose exec -T kafka-tools python -V >/dev/null

printf 'Phase 5B run_id=%s\n' "$run_id"
printf 'Creating isolated one-partition topic %s and consumer group %s\n' "$topic" "$group_id"

# Intentionally do not use --if-not-exists: reusing a run ID must fail closed,
# otherwise old records or committed offsets could invalidate the experiment.
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-a:9092 --create --topic "$topic" \
  --partitions 1 --replication-factor 1 \
  --config cleanup.policy=delete --config retention.ms=604800000

# Query per-run database counts through the local administrative socket.
db_metrics() {
  p5_compose exec -T ledger-db psql -X -qAt -v ON_ERROR_STOP=1 \
    -U dr_admin -d dr_lab -v idem="$idempotency_key" -v group_id="$group_id" \
    -c "SELECT
      (SELECT count(*)::text FROM dr_kafka.processed_events WHERE idempotency_key = :'idem') || '|' ||
      (SELECT count(*)::text FROM dr_kafka.payment_effects WHERE idempotency_key = :'idem') || '|' ||
      (SELECT count(*)::text FROM dr_kafka.consumer_delivery_attempts WHERE idempotency_key = :'idem' AND consumer_group = :'group_id');"
}

read_committed_offset() {
  local offset_script
  offset_script=$(cat <<'PY'
import sys
from confluent_kafka import Consumer, TopicPartition
bootstrap, group_id, topic = sys.argv[1:4]
consumer = Consumer({
    "bootstrap.servers": bootstrap,
    "group.id": group_id,
    "enable.auto.commit": False,
    "enable.auto.offset.store": False,
})
try:
    committed = consumer.committed([TopicPartition(topic, 0)], timeout=10)
    print(committed[0].offset)
finally:
    consumer.close()
PY
)
  p5_compose exec -T kafka-tools python -c "$offset_script" \
    kafka-a:9092 "$group_id" "$topic" | tr -d '\r' | tail -n 1
}

initial_metrics="$(db_metrics | tr -d '\r')"
IFS='|' read -r initial_processed initial_effects initial_attempts <<<"$initial_metrics"
if [[ "${initial_processed:-}" != "0" || "${initial_effects:-}" != "0" || "${initial_attempts:-}" != "0" ]]; then
  echo "ERROR: run-specific idempotency key already exists in PostgreSQL: $initial_metrics" >&2
  exit 2
fi

producer_output="$(p5_compose exec -T kafka-tools python -m app produce \
  --bootstrap-servers kafka-a:9092 --topic "$topic" --count 1 \
  --account-id "$account_id" --amount-minor "$amount_minor" --currency "$currency" \
  --idempotency-key "$idempotency_key")"
printf '%s\n' "$producer_output"

# First pass: PostgreSQL commits the effect; deterministic exit 86 happens
# before Consumer.commit(message=...) is reached.
set +e
first_output="$(p5_compose exec -T kafka-tools python -m app consume \
  --bootstrap-servers kafka-a:9092 --topic "$topic" \
  --group-id "$group_id" --max-messages 1 --session-timeout-ms 6000 --crash-after-db-commit 2>&1)"
first_exit_code=$?
set -e
printf '%s\n' "$first_output" | tee "$first_log"

first_metrics_raw="$(db_metrics | tr -d '\r')"
IFS='|' read -r first_processed first_effects first_attempts <<<"$first_metrics_raw"
offset_after_crash="$(read_committed_offset)"

if [[ "$first_exit_code" != "86" ]]; then
  echo "ERROR: expected injected exit code 86 after DB commit, received $first_exit_code" >&2
  exit 1
fi
if ! grep -q 'APPLIED ' <<<"$first_output" || ! grep -q 'FAULT_INJECTION:' <<<"$first_output"; then
  echo "ERROR: first consumer output did not prove APPLIED followed by crash injection" >&2
  exit 1
fi
if ! grep -Fq "APPLIED topic=$topic partition=0 offset=0" <<<"$first_output" \
  || ! grep -Fq "idempotency_key=$idempotency_key" <<<"$first_output"; then
  echo "ERROR: first pass did not process the unique event at partition 0 / offset 0" >&2
  exit 1
fi
first_event_id="$(sed -nE 's/^APPLIED .*event_id=([^ ]+) .*/\1/p' <<<"$first_output" | head -n 1)"
if [[ "$first_processed" != "1" || "$first_effects" != "1" || "$first_attempts" != "1" ]]; then
  echo "ERROR: expected DB commit to persist exactly one event/effect/attempt after crash; got $first_metrics_raw" >&2
  exit 1
fi
if [[ "$offset_after_crash" != "-1001" ]]; then
  echo "ERROR: expected no committed Kafka offset after injected crash, got $offset_after_crash" >&2
  exit 1
fi
printf 'Verified crash window: DB rows committed; Kafka committed offset remains absent (%s).\n' "$offset_after_crash"

# Second pass: same group and topic must receive the same record from offset 0.
replay_output="$(p5_compose exec -T kafka-tools python -m app consume \
  --bootstrap-servers kafka-a:9092 --topic "$topic" \
  --group-id "$group_id" --max-messages 1 --idle-timeout-sec 30 --session-timeout-ms 6000 2>&1)"
printf '%s\n' "$replay_output" | tee "$replay_log"

if ! grep -Fq "DUPLICATE_NOOP topic=$topic partition=0 offset=0" <<<"$replay_output" \
  || ! grep -Fq "idempotency_key=$idempotency_key" <<<"$replay_output"; then
  echo "ERROR: restarted consumer did not redeliver the same offset/idempotency key as a duplicate" >&2
  exit 1
fi
replay_event_id="$(sed -nE 's/^DUPLICATE_NOOP .*event_id=([^ ]+) .*/\1/p' <<<"$replay_output" | head -n 1)"
same_event_identity=0
if [[ -n "$first_event_id" && "$first_event_id" == "$replay_event_id" ]]; then
  same_event_identity=1
fi

final_metrics_raw="$(db_metrics | tr -d '\r')"
IFS='|' read -r final_processed final_effects final_attempts <<<"$final_metrics_raw"
offset_after_redelivery="$(read_committed_offset)"

# Evaluate the end-to-end invariants and persist machine-readable evidence.
PYTHONPATH="$P5_DIR" python3 - "$run_id" "$topic" "$group_id" "$idempotency_key" \
  "$first_exit_code" "$offset_after_crash" "$first_processed" "$first_effects" "$first_attempts" \
  "$first_event_id" \
  "$replay_output" "$same_event_identity" "$offset_after_redelivery" "$final_processed" "$final_effects" "$final_attempts" \
  "$report_file" <<'PY'
import json
import sys
from pathlib import Path
from app.crash_recovery import evaluate_crash_recovery

(
    run_id, topic, group_id, idempotency_key,
    first_exit_code, offset_after_crash, first_processed, first_effects, first_attempts,
    first_event_id, replay_output, same_event_identity, offset_after_redelivery, final_processed, final_effects, final_attempts,
    report_file,
) = sys.argv[1:]

def metrics(processed, effects, attempts):
    return {
        "processed_events": int(processed),
        "payment_effects": int(effects),
        "delivery_attempts": int(attempts),
    }

first = metrics(first_processed, first_effects, first_attempts)
final = metrics(final_processed, final_effects, final_attempts)
evaluation = evaluate_crash_recovery(
    first_exit_code=int(first_exit_code),
    offset_after_crash=int(offset_after_crash),
    first_metrics=first,
    replay_output=replay_output,
    same_event_identity=bool(int(same_event_identity)),
    offset_after_redelivery=int(offset_after_redelivery),
    final_metrics=final,
)
report = {
    "phase": "5B",
    "run_id": run_id,
    "topic": topic,
    "partition": 0,
    "consumer_group": group_id,
    "idempotency_key": idempotency_key,
    "event_id": first_event_id,
    "delivery_semantics": "at-least-once with PostgreSQL idempotent sink",
    "first_delivery": {
        "exit_code": int(first_exit_code),
        "committed_offset_after_crash": int(offset_after_crash),
        "database_metrics": first,
    },
    "redelivery": {
        "committed_offset_after_redelivery": int(offset_after_redelivery),
        "database_metrics": final,
        "duplicate_noop_observed": "DUPLICATE_NOOP" in replay_output,
    },
    "checks": evaluation["checks"],
    "passed": evaluation["passed"],
}
Path(report_file).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("\n--- Phase 5B crash-recovery report ---")
print(json.dumps(report, indent=2, sort_keys=True))
if not evaluation["passed"]:
    raise SystemExit("Phase 5B FAILED: one or more crash-recovery invariants were not met")
PY

printf '\nPASS: PostgreSQL effect committed once, Kafka offset remained uncommitted at crash,\n'
printf '      the same record was redelivered and deduplicated, then offset advanced to 1.\n'
printf 'Report: %s\n' "$report_file"
printf 'Consumer logs: %s %s\n' "$first_log" "$replay_log"

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

p5_require_docker
p5_ensure_env

run_id="${P5C_RUN_ID:-p5c-$(date -u +%Y%m%dT%H%M%SZ)-$$}"
event_count="${P5C_EVENT_COUNT:-6}"
b_prefix_count="${P5C_B_PREFIX_COUNT:-2}"
return_event_count="${P5C_RETURN_EVENT_COUNT:-2}"
catchup_timeout="${P5C_CATCHUP_TIMEOUT_SEC:-120}"
offset_timeout="${P5C_OFFSET_SYNC_TIMEOUT_SEC:-90}"
amount_minor="${P5C_AMOUNT_MINOR:-12500}"
currency="${P5C_CURRENCY:-VND}"

if [[ "${P5C_CONFIRM_B_FENCED:-NO}" != "YES" ]]; then
  echo "ERROR: confirm that uncontrolled Region B producers are frozen/fenced before failback." >&2
  echo "Re-run with P5C_CONFIRM_B_FENCED=YES only after the B-side write freeze is in effect." >&2
  exit 2
fi
if [[ ! "$run_id" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,35}$ ]]; then
  echo "ERROR: P5C_RUN_ID must be 1-36 safe characters (letters, digits, underscore, hyphen)" >&2
  exit 2
fi
for value_name in event_count b_prefix_count return_event_count catchup_timeout offset_timeout amount_minor; do
  value="${!value_name}"
  if ! [[ "$value" =~ ^[0-9]+$ ]] || (( value <= 0 )); then
    echo "ERROR: $value_name must be a positive integer (received: $value)" >&2
    exit 2
  fi
done
if (( b_prefix_count >= event_count )); then
  echo "ERROR: P5C_B_PREFIX_COUNT must be smaller than P5C_EVENT_COUNT" >&2
  exit 2
fi
if [[ ! "$currency" =~ ^[A-Z]{3}$ ]]; then
  echo "ERROR: P5C_CURRENCY must be a three-letter uppercase code" >&2
  exit 2
fi

source_topic="dr.events.failback.${run_id}"
remote_topic="B.${source_topic}"
return_topic="dr.events.failback-return.${run_id}"
return_remote_topic="A.${return_topic}"
group_id="dr-failback-${run_id}"
account_id="p5c-${run_id}"
return_account_id="p5c-return-${run_id}"
remaining_count=$((event_count - b_prefix_count))

out_dir="$ROOT_DIR/.dr-kafka/phase5c"
mkdir -p "$out_dir"
report_file="$out_dir/${run_id}.report.json"
b_producer_log="$out_dir/${run_id}.b-producer.log"
b_consumer_log="$out_dir/${run_id}.b-prefix-consumer.log"
a_consumer_log="$out_dir/${run_id}.a-remainder-consumer.log"
return_producer_log="$out_dir/${run_id}.a-return-producer.log"
reverse_wait_log="$out_dir/${run_id}.b-to-a-catchup.json"
forward_wait_log="$out_dir/${run_id}.a-to-b-catchup.json"
source_snapshot="$out_dir/${run_id}.b-source.json"
target_snapshot="$out_dir/${run_id}.a-target.json"
return_source_snapshot="$out_dir/${run_id}.a-return-source.json"
return_target_snapshot="$out_dir/${run_id}.b-return-target.json"
mm2_config="$P5_DIR/config/mm2.properties"
original_config="$out_dir/${run_id}.mm2.original.properties"
config_changed=0
completed=0
lock_dir="$out_dir/.mm2-config.lock"

if ! mkdir "$lock_dir" 2>/dev/null; then
  echo "ERROR: another Phase 5C run may be managing MM2 config ($lock_dir exists)" >&2
  exit 2
fi
cp "$mm2_config" "$original_config"

p5c_restore_config() {
  cp "$original_config" "$mm2_config"
}

p5c_cleanup() {
  local rc=$?
  if [[ "$config_changed" == "1" ]]; then
    if [[ "$completed" == "1" && "$rc" == "0" ]]; then
      echo "Restoring default A->B MirrorMaker 2 direction..."
      p5c_restore_config
      if ! p5_compose up -d --force-recreate mm2; then
        echo "WARNING: failback test passed, but default A->B MM2 did not restart. Inspect compose logs." >&2
      fi
    else
      echo "Failback test did not complete. Stopping MM2 to avoid an accidental replication direction; restoring the saved default config." >&2
      p5_compose stop mm2 >/dev/null 2>&1 || true
      p5c_restore_config
      echo "MM2 is intentionally left STOPPED. Inspect the report/logs and choose a direction before restarting it." >&2
    fi
  fi
  rmdir "$lock_dir" 2>/dev/null || true
  return "$rc"
}
trap p5c_cleanup EXIT
trap 'exit 130' INT TERM

p5_compose exec -T kafka-a /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka-a:9092 >/dev/null
p5_compose exec -T kafka-b /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka-b:9092 >/dev/null
p5_compose exec -T ledger-db pg_isready -U dr_admin -d dr_lab >/dev/null

if ! grep -Eq '^A->B.enabled[[:space:]]*=[[:space:]]*true[[:space:]]*$' "$mm2_config"; then
  echo "ERROR: expected the saved baseline config to have A->B enabled before starting Phase 5C" >&2
  exit 2
fi

printf 'Phase 5C run_id=%s\n' "$run_id"
printf 'Controlled failback: B -> A; source topic=%s; remote topic=%s; group=%s\n' "$source_topic" "$remote_topic" "$group_id"
printf 'Write-safety gate: uncontrolled Region B producers confirmed frozen. Synthetic run-scoped producer will stop after %s events.\n' "$event_count"

# 1. Create an isolated B-local stream and write a finite, run-marked batch.
p5_compose exec -T kafka-b /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-b:9092 --create --topic "$source_topic" \
  --partitions 1 --replication-factor 1 \
  --config cleanup.policy=delete --config retention.ms=604800000

p5_compose exec -T kafka-tools python -m app produce \
  --bootstrap-servers kafka-b:9092 --topic "$source_topic" \
  --count "$event_count" --account-id "$account_id" \
  --amount-minor "$amount_minor" --currency "$currency" --run-id "$run_id" \
  --idempotency-key-prefix "p5c-${run_id}-b" \
  | tee "$b_producer_log"

# 2. B processes a prefix and commits its source-cluster group offset.
p5_compose exec -T kafka-tools python -m app consume \
  --bootstrap-servers kafka-b:9092 --topic "$source_topic" \
  --group-id "$group_id" --max-messages "$b_prefix_count" \
  --session-timeout-ms 6000 \
  | tee "$b_consumer_log"

committed_offset() {
  local bootstrap="$1" topic="$2"
  local code
  code='import sys; from confluent_kafka import Consumer, TopicPartition; b,g,t=sys.argv[1:4]; c=Consumer({"bootstrap.servers":b,"group.id":g,"enable.auto.commit":False,"enable.auto.offset.store":False}); r=c.committed([TopicPartition(t,0)],timeout=10); print(r[0].offset); c.close()'
  p5_compose exec -T kafka-tools python -c "$code" "$bootstrap" "$group_id" "$topic" | tr -d '\r' | tail -n 1
}

b_offset="$(committed_offset kafka-b:9092 "$source_topic")"
if [[ "$b_offset" != "$b_prefix_count" ]]; then
  echo "ERROR: B source group offset expected $b_prefix_count, got $b_offset" >&2
  exit 1
fi

# 3. Quiesce the old A->B replicator, then enable only B->A.
p5_compose stop mm2
config_changed=1
PYTHONPATH="$P5_DIR" python3 - "$mm2_config" "$source_topic" "$group_id" <<'PY'
import sys
from pathlib import Path
from app.failback import render_mm2_config
path, topic, group_id = sys.argv[1:]
base = Path(path).read_text(encoding="utf-8")
Path(path).write_text(render_mm2_config(base, direction="B_TO_A", topic=topic, group_id=group_id), encoding="utf-8")
PY
p5_compose up -d --force-recreate mm2

# 4. Snapshot B source and wait until the B-origin remote topic is complete at A.
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-b:9092 --topic "$source_topic" --run-id "$run_id" \
  > "$source_snapshot"
# wait-catchup reads the frozen snapshot from inside the tools container.
docker cp "$source_snapshot" "dr-kafka-tools:/tmp/${run_id}.b-source.json" >/dev/null
p5_compose exec -T kafka-tools python -m app lag-probe wait-catchup \
  --run-id "$run_id" --source-file "/tmp/${run_id}.b-source.json" \
  --target-bootstrap-servers kafka-a:9092 --target-topic "$remote_topic" \
  --timeout-sec "$catchup_timeout" --scan-timeout-sec 30 --poll-interval-sec 2 \
  | tee "$reverse_wait_log"
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-a:9092 --topic "$remote_topic" --run-id "$run_id" \
  > "$target_snapshot"

# 5. Wait until MM2 has translated and synchronized B's inactive group offset to A.
translated_offset="-1001"
for attempt in $(seq 1 "$offset_timeout"); do
  translated_offset="$(committed_offset kafka-a:9092 "$remote_topic")"
  if [[ "$translated_offset" == "$b_prefix_count" ]]; then
    break
  fi
  sleep 1
done
if [[ "$translated_offset" != "$b_prefix_count" ]]; then
  echo "ERROR: B->A group offset did not synchronize. Expected $b_prefix_count, got $translated_offset" >&2
  p5_compose logs --tail=100 mm2 >&2 || true
  exit 1
fi
printf 'Verified translated A group offset=%s before consumer takeover.\n' "$translated_offset"
# The source B group still has the pre-failback offset. Stop B->A MM2 now so
# periodic group-offset sync cannot overwrite A's newer offset after takeover.
p5_compose stop mm2

# 6. A resumes the same group on the B-origin remote topic and processes only the tail.
p5_compose exec -T kafka-tools python -m app consume \
  --bootstrap-servers kafka-a:9092 --topic "$remote_topic" \
  --group-id "$group_id" --max-messages "$remaining_count" \
  --session-timeout-ms 6000 \
  | tee "$a_consumer_log"
a_offset_after="$(committed_offset kafka-a:9092 "$remote_topic")"
if [[ "$a_offset_after" != "$event_count" ]]; then
  echo "ERROR: A committed offset expected $event_count after takeover, got $a_offset_after" >&2
  exit 1
fi

metrics_raw="$(p5_compose exec -T ledger-db psql -X -qAt -v ON_ERROR_STOP=1 \
  -U dr_admin -d dr_lab -v account_id="$account_id" -v group_id="$group_id" \
  -c "SELECT (SELECT count(*) FROM dr_kafka.processed_events pe JOIN dr_kafka.payment_effects fx ON fx.event_id=pe.event_id WHERE fx.account_id=:'account_id') || '|' || (SELECT count(*) FROM dr_kafka.payment_effects WHERE account_id=:'account_id') || '|' || (SELECT count(*) FROM dr_kafka.consumer_delivery_attempts WHERE consumer_group=:'group_id');" | tr -d '\r')"
IFS='|' read -r processed_count payment_effects delivery_attempts <<<"$metrics_raw"
if [[ "$processed_count" != "$event_count" || "$payment_effects" != "$event_count" || "$delivery_attempts" != "$event_count" ]]; then
  echo "ERROR: database reconciliation failed: $metrics_raw expected $event_count|$event_count|$event_count" >&2
  exit 1
fi

# 7. Controlled writer authority is now A. MM2 is already stopped; restore A->B only and prove new A events mirror back.
PYTHONPATH="$P5_DIR" python3 - "$mm2_config" "$return_topic" "$group_id" <<'PY'
import sys
from pathlib import Path
from app.failback import render_mm2_config
path, topic, group_id = sys.argv[1:]
base = Path(path).read_text(encoding="utf-8")
# Preserve the normal A->B allow-list and add this exact return-generation topic.
original = Path(path).read_text(encoding="utf-8")
value = None
for line in original.splitlines():
    if line.lstrip().startswith("A->B.topics") and "=" in line:
        value = line.split("=", 1)[1].strip()
        break
Path(path).write_text(render_mm2_config(base, direction="A_TO_B", topic=topic, group_id="dr-ledger-consumer", forward_topic_pattern=value), encoding="utf-8")
PY
p5_compose up -d --force-recreate mm2

p5_compose exec -T kafka-a /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka-a:9092 --create --topic "$return_topic" \
  --partitions 1 --replication-factor 1 \
  --config cleanup.policy=delete --config retention.ms=604800000
p5_compose exec -T kafka-tools python -m app produce \
  --bootstrap-servers kafka-a:9092 --topic "$return_topic" \
  --count "$return_event_count" --account-id "$return_account_id" \
  --amount-minor "$amount_minor" --currency "$currency" --run-id "$run_id" \
  --idempotency-key-prefix "p5c-${run_id}-a" \
  | tee "$return_producer_log"
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-a:9092 --topic "$return_topic" --run-id "$run_id" \
  > "$return_source_snapshot"
docker cp "$return_source_snapshot" "dr-kafka-tools:/tmp/${run_id}.a-return-source.json" >/dev/null
p5_compose exec -T kafka-tools python -m app lag-probe wait-catchup \
  --run-id "$run_id" --source-file "/tmp/${run_id}.a-return-source.json" \
  --target-bootstrap-servers kafka-b:9092 --target-topic "$return_remote_topic" \
  --timeout-sec "$catchup_timeout" --scan-timeout-sec 30 --poll-interval-sec 2 \
  | tee "$forward_wait_log"
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-b:9092 --topic "$return_remote_topic" --run-id "$run_id" \
  > "$return_target_snapshot"

# 8. Build a machine-readable audit report from observed state.
PYTHONPATH="$P5_DIR" python3 - "$report_file" "$run_id" "$source_topic" "$remote_topic" "$group_id" \
  "$event_count" "$b_prefix_count" "$b_offset" "$translated_offset" "$a_offset_after" \
  "$processed_count" "$payment_effects" "$delivery_attempts" "$return_topic" "$return_remote_topic" \
  "$return_event_count" <<'PY'
import json, sys
from pathlib import Path
from app.failback import build_failback_report
(report_path, run_id, source_topic, remote_topic, group_id, event_count, prefix, b_offset,
 a_before, a_after, processed, effects, attempts, return_topic, return_remote, return_count) = sys.argv[1:]
base = Path(report_path).parent
source = json.loads((base / f"{run_id}.b-source.json").read_text())
target = json.loads((base / f"{run_id}.a-target.json").read_text()) if (base / f"{run_id}.a-target.json").exists() else None
# wait-catchup uses snapshots internally; take a fresh final target snapshot for the report.
if target is None:
    raise SystemExit("target snapshot must be captured before report generation")
return_source = json.loads((base / f"{run_id}.a-return-source.json").read_text())
return_target = json.loads((base / f"{run_id}.b-return-target.json").read_text())
report = build_failback_report(
    run_id=run_id, source_topic=source_topic, remote_topic=remote_topic, group_id=group_id,
    event_count=int(event_count), b_prefix_count=int(prefix), b_offset=int(b_offset),
    a_offset_before_takeover=int(a_before), a_offset_after_takeover=int(a_after),
    source_snapshot=source, target_snapshot=target,
    db_metrics={"processed_events": int(processed), "payment_effects": int(effects), "delivery_attempts": int(attempts)},
    return_source_topic=return_topic, return_remote_topic=return_remote,
    return_source_count=len(return_source.get("records", [])), return_target_count=len(return_target.get("records", [])),
    checks={"operator_confirmed_uncontrolled_b_writers_fenced": True, "synthetic_b_writer_stopped_after_finite_batch": True, "only_one_mm2_direction_enabled_at_a_time": True, "reverse_mm2_stopped_before_a_consumer_takeover": True},
)
Path(report_path).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(report, indent=2, sort_keys=True))
if not report["passed"]:
    raise SystemExit(1)
PY

completed=1
printf '\nPhase 5C PASS. Report: %s\n' "$report_file"

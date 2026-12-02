#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

p5_require_docker
p5_ensure_env

run_id="${P5A_RUN_ID:-p5a-$(date -u +%Y%m%dT%H%M%SZ)-$$}"
rate="${P5A_RATE_PER_SEC:-5}"
warmup_sec="${P5A_WARMUP_SEC:-8}"
outage_sec="${P5A_OUTAGE_SEC:-12}"
max_producer_sec="${P5A_MAX_PRODUCER_SEC:-600}"
catchup_timeout_sec="${P5A_CATCHUP_TIMEOUT_SEC:-120}"
source_topic="${P5A_SOURCE_TOPIC:-dr.events.replication-probe}"
target_topic="${P5A_TARGET_TOPIC:-A.dr.events.replication-probe}"

if [[ ! "$run_id" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; then
  echo "ERROR: P5A_RUN_ID must be 1-64 safe characters (letters, digits, dot, underscore, hyphen)" >&2
  exit 2
fi
for value_name in warmup_sec outage_sec max_producer_sec catchup_timeout_sec; do
  value="${!value_name}"
  if [[ ! "$value" =~ ^[0-9]+$ ]] || (( value <= 0 )); then
    echo "ERROR: $value_name must be a positive integer (received: $value)" >&2
    exit 2
  fi
done
if ! awk -v rate="$rate" 'BEGIN { exit !(rate > 0 && rate <= 1000) }'; then
  echo "ERROR: P5A_RATE_PER_SEC must be > 0 and <= 1000" >&2
  exit 2
fi
if (( max_producer_sec <= warmup_sec + outage_sec )); then
  echo "ERROR: P5A_MAX_PRODUCER_SEC must exceed warmup + outage time" >&2
  exit 2
fi

out_dir="$ROOT_DIR/.dr-kafka/phase5a"
mkdir -p "$out_dir"
container_prefix="/tmp/${run_id}"
stop_file="${container_prefix}.stop"
producer_log="${container_prefix}.producer.log"
producer_pid_file="${container_prefix}.producer.pid"
producer_exit="${container_prefix}.producer.exit"
producer_result="${container_prefix}.producer.json"
source_before_host="$out_dir/${run_id}.source-before.json"
source_failure_host="$out_dir/${run_id}.source-at-failure.json"
target_failure_host="$out_dir/${run_id}.target-at-failure.json"
baseline_report_host="$out_dir/${run_id}.baseline-report.json"
outage_report_host="$out_dir/${run_id}.outage-report.json"
catchup_report_host="$out_dir/${run_id}.catchup-report.json"
final_report_host="$out_dir/${run_id}.report.json"

producer_started=0
mm2_stopped=0
cleanup() {
  local rc=$?
  if (( producer_started == 1 )); then
    docker exec dr-kafka-tools sh -c "touch '$stop_file'" >/dev/null 2>&1 || true
    for _ in $(seq 1 40); do
      if docker exec dr-kafka-tools sh -c "test -f '$producer_exit'" >/dev/null 2>&1; then
        break
      fi
      sleep 0.25
    done
    if ! docker exec dr-kafka-tools sh -c "test -f '$producer_exit'" >/dev/null 2>&1 \
      && docker exec dr-kafka-tools sh -c "test -f '$producer_pid_file'" >/dev/null 2>&1; then
      producer_pid="$(docker exec dr-kafka-tools sh -c "cat '$producer_pid_file'")"
      docker exec dr-kafka-tools sh -c "kill '$producer_pid'" >/dev/null 2>&1 || true
    fi
  fi
  if (( mm2_stopped == 1 )); then
    p5_compose start mm2 >/dev/null 2>&1 || true
  fi
  return "$rc"
}
trap cleanup EXIT

# Require the existing lab to be up; this exercise must not reset volumes.
p5_compose exec -T kafka-a /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka-a:9092 --describe --topic "$source_topic" >/dev/null
p5_compose exec -T kafka-tools python -V >/dev/null
if ! p5_compose ps --status running --services | grep -Fxq mm2; then
  echo "ERROR: MirrorMaker 2 must be running before Phase 5A starts" >&2
  exit 2
fi

# Reload the updated topic allow-list. MM2's properties file is a bind mount;
# force-recreate ensures an already-running container picks up the new file.
mm2_stopped=1
p5_compose up -d --force-recreate mm2 >/dev/null
for _ in $(seq 1 30); do
  if p5_compose ps --status running --services | grep -Fxq mm2; then
    break
  fi
  sleep 1
done
if ! p5_compose ps --status running --services | grep -Fxq mm2; then
  echo "ERROR: MirrorMaker 2 did not become running after config reload" >&2
  p5_compose logs --tail=60 mm2 >&2 || true
  exit 1
fi
mm2_stopped=0

# A single stable key keeps the probe stream ordered in one partition.
docker exec dr-kafka-tools rm -f "$stop_file" "$producer_log" "$producer_pid_file" "$producer_exit" "$producer_result"
docker exec -d dr-kafka-tools sh -c \
  "python -m app lag-probe produce --bootstrap-servers kafka-a:9092 --topic '$source_topic' --run-id '$run_id' --rate-per-sec '$rate' --stop-file '$stop_file' --result-file '$producer_result' --max-duration-sec '$max_producer_sec' > '$producer_log' 2>&1 & child_pid=\$!; printf '%s' \$child_pid > '$producer_pid_file'; wait \$child_pid; producer_rc=\$?; printf '%s' \$producer_rc > '$producer_exit'"
producer_started=1

printf 'Phase 5A run_id=%s rate=%s events/sec warmup=%ss planned_mm2_outage=%ss\n' \
  "$run_id" "$rate" "$warmup_sec" "$outage_sec"
sleep "$warmup_sec"

# Give MM2's topic refresh cycle time to create the remote topic before snapshots.
remote_topic_ready=0
for _ in $(seq 1 30); do
  if p5_compose exec -T kafka-b /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka-b:9092 --list 2>/dev/null | grep -Fxq "$target_topic"; then
    remote_topic_ready=1
    break
  fi
  sleep 1
done
if [[ "$remote_topic_ready" != "1" ]]; then
  echo "ERROR: remote topic $target_topic was not created by MM2 during warmup" >&2
  p5_compose logs --tail=60 mm2 >&2 || true
  exit 1
fi

# Freeze a source baseline and wait until B contains every baseline sequence.
# The producer stays live, so B may legitimately have newer sequences as well.
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-a:9092 --topic "$source_topic" --run-id "$run_id" \
  > "$source_before_host"

docker cp "$source_before_host" "dr-kafka-tools:${container_prefix}.source-before.json" >/dev/null
printf 'Waiting for the pre-fault baseline to replicate to Region B...\n'
if ! p5_compose exec -T kafka-tools python -m app lag-probe wait-catchup \
  --run-id "$run_id" \
  --source-file "${container_prefix}.source-before.json" \
  --target-bootstrap-servers kafka-b:9092 --target-topic "$target_topic" \
  --timeout-sec "$catchup_timeout_sec" --scan-timeout-sec 30 --poll-interval-sec 2 \
  --allow-target-ahead \
  > "$baseline_report_host"; then
  echo "ERROR: Region B did not contain the frozen pre-fault baseline within ${catchup_timeout_sec}s" >&2
  cat "$baseline_report_host" >&2 || true
  p5_compose logs --tail=80 mm2 >&2 || true
  exit 2
fi
printf 'Baseline is present at Region B; newer sequences are allowed while the producer remains active.\n'

printf 'Stopping MirrorMaker 2 while the producer continues...\n'
mm2_stopped=1
p5_compose stop mm2 >/dev/null
mm2_stopped_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
sleep "$outage_sec"

# Stop only the probe producer, flush all acknowledged A writes, and keep MM2
# down while both sides are measured at a stable point.
docker exec dr-kafka-tools sh -c "touch '$stop_file'"
producer_waited=0
for _ in $(seq 1 120); do
  if docker exec dr-kafka-tools sh -c "test -f '$producer_exit'" >/dev/null 2>&1; then
    producer_waited=1
    break
  fi
  sleep 0.5
done
if [[ "$producer_waited" != "1" ]]; then
  echo "ERROR: probe producer did not stop/flush within 60 seconds" >&2
  docker exec dr-kafka-tools sh -c "cat '$producer_log'" >&2 || true
  exit 1
fi
producer_rc="$(docker exec dr-kafka-tools sh -c "cat '$producer_exit'")"
docker exec dr-kafka-tools sh -c "cat '$producer_log'"
if [[ "$producer_rc" != "0" ]]; then
  echo "ERROR: probe producer exited with status $producer_rc" >&2
  exit 1
fi
if ! docker exec dr-kafka-tools python -c \
  "import json; r=json.load(open('$producer_result', encoding='utf-8')); assert r['stop_reason'] == 'controlled_stop' and r['delivered_count'] > 0"; then
  echo "ERROR: probe reached its safety max-duration instead of the controlled stop" >&2
  exit 1
fi

# Define the simulated permanent Region A loss point after all acknowledged source
# writes have flushed and immediately before taking the authoritative A/B snapshots.
failure_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf 'Simulated Region A loss timestamp: %s\n' "$failure_at"
printf 'Capturing source and target high-watermarks while MM2 is stopped...\n'
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-a:9092 --topic "$source_topic" --run-id "$run_id" \
  > "$source_failure_host"
p5_compose exec -T kafka-tools python -m app lag-probe snapshot \
  --bootstrap-servers kafka-b:9092 --topic "$target_topic" --run-id "$run_id" \
  > "$target_failure_host"
docker cp "$source_failure_host" "dr-kafka-tools:${container_prefix}.source-at-failure.json" >/dev/null
docker cp "$target_failure_host" "dr-kafka-tools:${container_prefix}.target-at-failure.json" >/dev/null
p5_compose exec -T kafka-tools python -m app lag-probe compare \
  --run-id "$run_id" \
  --source-file "${container_prefix}.source-at-failure.json" \
  --target-file "${container_prefix}.target-at-failure.json" \
  --failure-at "$failure_at" \
  > "$outage_report_host"

printf '\n--- RPO / replication lag at simulated Region A loss ---\n'
cat "$outage_report_host"

printf '\nRestarting MirrorMaker 2 and measuring catch-up...\n'
p5_compose start mm2 >/dev/null
mm2_restarted_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
mm2_stopped=0
p5_compose exec -T kafka-tools python -m app lag-probe wait-catchup \
  --run-id "$run_id" \
  --source-file "${container_prefix}.source-at-failure.json" \
  --target-bootstrap-servers kafka-b:9092 --target-topic "$target_topic" \
  --timeout-sec "$catchup_timeout_sec" --scan-timeout-sec 30 --poll-interval-sec 2 \
  > "$catchup_report_host"

python3 - "$run_id" "$producer_result" "$outage_report_host" "$catchup_report_host" "$final_report_host" "$outage_sec" "$mm2_stopped_at" "$mm2_restarted_at" "$failure_at" <<'PY'
import json
import sys
from datetime import datetime
from pathlib import Path
from subprocess import check_output

run_id, producer_path, outage_path, catchup_path, final_path, planned_outage, mm2_stopped_at, mm2_restarted_at, failure_at = sys.argv[1:]
producer = json.loads(check_output(["docker", "exec", "dr-kafka-tools", "cat", producer_path], text=True))
outage = json.loads(Path(outage_path).read_text(encoding="utf-8"))
catchup = json.loads(Path(catchup_path).read_text(encoding="utf-8"))
if producer.get("delivered_count") != outage.get("source_count"):
    raise SystemExit(
        f"source snapshot count {outage.get('source_count')} does not match "
        f"producer acknowledgements {producer.get('delivered_count')}"
    )
if not catchup.get("is_caught_up"):
    raise SystemExit("target did not catch up to every source probe sequence")
mm2_down_seconds = (
    datetime.fromisoformat(mm2_restarted_at.replace("Z", "+00:00"))
    - datetime.fromisoformat(mm2_stopped_at.replace("Z", "+00:00"))
).total_seconds()
report = {
    "phase": "5A",
    "run_id": run_id,
    "mm2_outage": {
        "planned_seconds": int(planned_outage),
        "actual_seconds": round(mm2_down_seconds, 3),
        "stopped_at": mm2_stopped_at,
        "restart_command_completed_at": mm2_restarted_at,
        "simulated_region_a_loss_at": failure_at,
    },
    "producer": {key: producer.get(key) for key in ("rate_per_sec", "attempted_count", "delivered_count", "started_at", "finished_at", "duration_seconds", "stop_reason")},
    "at_simulated_region_a_loss": outage,
    "after_mirrormaker_recovery": catchup,
    "interpretation": {
        "actual_mm2_outage_seconds": round(mm2_down_seconds, 3),
        "events_not_replicated_at_failure": outage.get("events_not_replicated"),
        "potential_lost_events_if_region_a_is_permanently_lost": outage.get("potential_data_loss_events_on_permanent_source_loss"),
        "rpo_seconds_at_failure": outage.get("rpo_seconds_at_failure"),
        "catchup_seconds_after_mm2_restart": catchup.get("catchup_seconds"),
        "recovered_all_probe_events": catchup.get("is_caught_up"),
    },
}
Path(final_path).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"\nPhase 5A report: {final_path}")
print(json.dumps(report["interpretation"], indent=2, sort_keys=True))
PY

#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "${ROOT_DIR}/scripts/postgres/lib.sh"
source "${ROOT_DIR}/scripts/kafka/lib.sh"

region_db="${P7X_DB_REGION:-A}"
region_kafka="${P7X_KAFKA_REGION:-$region_db}"
run_id="${P7X_RUN_ID:-p7x-$(date -u +%Y%m%dT%H%M%S)-$$}"
group_id="${P7X_GROUP_ID:-dr-p7x-integrated-ledger}"
idle_timeout="${P7X_IDLE_TIMEOUT_SEC:-5}"
max_messages="${P7X_MAX_MESSAGES:-0}"
produce_probe="${P7X_PRODUCE_PROBE:-YES}"
topic_list="${P7X_TOPICS:-}"

case "$region_db" in A|B) ;; *) echo "P7X_DB_REGION must be A or B" >&2; exit 2;; esac
case "$region_kafka" in A|B) ;; *) echo "P7X_KAFKA_REGION must be A or B" >&2; exit 2;; esac
[[ "$region_db" == "$region_kafka" ]] || {
  echo "ERROR: this DR runbook requires Kafka and PostgreSQL to be selected in the same Region." >&2
  exit 2
}
[[ "$run_id" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,35}$ ]] || { echo "P7X_RUN_ID must be 1-36 safe characters" >&2; exit 2; }
[[ "$group_id" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$ ]] || { echo "P7X_GROUP_ID contains unsupported characters" >&2; exit 2; }
[[ "$idle_timeout" =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "P7X_IDLE_TIMEOUT_SEC must be numeric" >&2; exit 2; }
[[ "$max_messages" =~ ^[0-9]+$ ]] || { echo "P7X_MAX_MESSAGES must be a non-negative integer" >&2; exit 2; }
[[ "$produce_probe" == YES || "$produce_probe" == NO ]] || { echo "P7X_PRODUCE_PROBE must be YES or NO" >&2; exit 2; }

# macOS ships Bash 3.2 by default; avoid Bash 4 lowercase parameter expansion.
case "$region_db" in
  A) pg_service="pg-a" ;;
  B) pg_service="pg-b" ;;
esac
case "$region_kafka" in
  A) kafka_service="kafka-a" ;;
  B) kafka_service="kafka-b" ;;
esac
bootstrap="${kafka_service}:9092"
probe_topic="dr.events.payments"
key_prefix="${run_id}-probe"
key="${key_prefix}-0"

assert_service_running "$pg_service"
role="$(psql_service "$pg_service" -Atqc 'SELECT pg_is_in_recovery()')"
[[ "$role" == "f" ]] || { echo "ERROR: ${pg_service} is not the writable PostgreSQL primary." >&2; exit 3; }

# The PG init schema is physically replicated. Fail closed if the migration was not installed.
schema_ready="$(psql_service "$pg_service" -Atqc "SELECT to_regclass('dr_kafka.processed_events') IS NOT NULL AND to_regclass('dr_kafka.payment_effects') IS NOT NULL")"
[[ "$schema_ready" == "t" ]] || {
  echo "ERROR: dr_kafka schema is missing. Run make p7x-db-init while one PostgreSQL primary and standby are running." >&2
  exit 4
}

p5_require_docker
p5_ensure_env
docker network inspect enterprise-dr-pg-lab-net >/dev/null 2>&1 || {
  echo "ERROR: PostgreSQL network enterprise-dr-pg-lab-net is missing. Start the PostgreSQL Phase 2 stack first." >&2
  exit 5
}

if ! p5_compose exec -T "$kafka_service" /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server "$bootstrap" >/dev/null; then
  echo "ERROR: ${kafka_service} broker API probe failed." >&2
  exit 6
fi

# Load PostgreSQL credentials from the local-only file, never print them.
app_password="${APP_PASSWORD:-local_only_app_password}"
postgres_db="${POSTGRES_DB:-dr_lab}"
database_url="$(python3 - "$app_password" "$pg_service" "$postgres_db" <<'PY'
from urllib.parse import quote
import sys
password, host, database = sys.argv[1:]
print(f"postgresql://dr_app:{quote(password, safe='')}@{host}:5432/{database}")
PY
)"

# A fresh probe proves the exact selected Kafka cluster can commit an idempotent DB effect
# into the selected PostgreSQL writer. It is deliberately finite and run-scoped.
if [[ "$produce_probe" == YES ]]; then
  p5_compose exec -T "$kafka_service" /opt/kafka/bin/kafka-topics.sh \
    --bootstrap-server "$bootstrap" --create --if-not-exists --topic "$probe_topic" \
    --partitions 6 --replication-factor 1 --config cleanup.policy=delete --config retention.ms=604800000 >/dev/null
  p5_compose run --rm -T --no-deps -e "DATABASE_URL=${database_url}" kafka-tools-pg \
    python -m app produce --bootstrap-servers "$bootstrap" --topic "$probe_topic" \
    --count 1 --account-id "phase7-${region_db}" --amount-minor 1 --currency VND \
    --idempotency-key-prefix "$key_prefix" --run-id "$run_id"
fi

if [[ -z "$topic_list" ]]; then
  # Always consume the selected Region's local topics. Add imported topics only
  # when MM2 has actually created them; subscribing to a missing remote topic
  # can otherwise surface UNKNOWN_TOPIC_OR_PART during initial Region-A setup.
  # Consume payment-contract topics only. The replication-probe topic carries
  # Phase 5A telemetry, not payment events, and must never reach this DB sink.
  topic_list="${probe_topic}"
  other_region="A"
  [[ "$region_kafka" == A ]] && other_region="B"
  available_topics="$(p5_compose exec -T "$kafka_service" /opt/kafka/bin/kafka-topics.sh \
    --bootstrap-server "$bootstrap" --list)"
  for base_topic in dr.events.payments; do
    if grep -Fqx "${other_region}.${base_topic}" <<<"$available_topics"; then
      topic_list+=",${other_region}.${base_topic}"
    fi
  done
fi

# Remove remote topics that have not been created yet; missing remote topics are not fatal
# for this finite consumer run because the local probe topic is guaranteed to exist.
consumer_log="$(mktemp)"
cleanup() { rm -f "$consumer_log"; }
trap cleanup EXIT
p5_compose run --rm -T --no-deps -e "DATABASE_URL=${database_url}" kafka-tools-pg \
  python -m app consume --bootstrap-servers "$bootstrap" --topics "$topic_list" \
  --group-id "$group_id" --max-messages "$max_messages" \
  --idle-timeout-sec "$idle_timeout" --session-timeout-ms 6000 | tee "$consumer_log"

delivered="$(sed -n 's/.*Consumer stopped: delivered=\([0-9][0-9]*\).*/\1/p' "$consumer_log" | tail -n 1)"
[[ -n "$delivered" ]] || { echo "ERROR: consumer did not emit its final delivery summary." >&2; exit 7; }
if [[ "$produce_probe" == YES && "$delivered" -lt 1 ]]; then
  echo "ERROR: consumer did not process the run-scoped probe event." >&2
  exit 8
fi

if [[ "$produce_probe" == YES ]]; then
  metrics="$(psql_service "$pg_service" -Atqc "SELECT (SELECT COUNT(*) FROM dr_kafka.processed_events WHERE idempotency_key='${key}')::text || '|' || (SELECT COUNT(*) FROM dr_kafka.payment_effects WHERE idempotency_key='${key}')::text")"
  [[ "$metrics" == "1|1" ]] || { echo "ERROR: expected exactly one processed row and one payment effect for ${key}; got ${metrics}." >&2; exit 9; }
else
  key=""
  metrics="not-applicable"
fi

receipt_dir="${ROOT_DIR}/.dr-phase7/consumer-smoke"
mkdir -p "$receipt_dir"
python3 - "$receipt_dir/region-${region_db}.json" "$region_db" "$region_kafka" "$run_id" "$group_id" "$topic_list" "$key" "$delivered" "$metrics" <<'PY'
import json, sys
from datetime import datetime, timezone
from pathlib import Path
path, db_region, kafka_region, run_id, group_id, topics, key, delivered, metrics = sys.argv[1:]
payload = {
    "verified": True,
    "database_region": db_region,
    "kafka_region": kafka_region,
    "run_id": run_id,
    "consumer_group": group_id,
    "topics": [x.strip() for x in topics.split(",") if x.strip()],
    "probe_idempotency_key": key or None,
    "delivered_messages": int(delivered),
    "probe_metrics": metrics,
    "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
}
open(path, "w", encoding="utf-8").write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
audit_path = str(Path(path).parents[1] / "events.jsonl")
record = {
    "event_id": str(__import__("uuid").uuid4()),
    "timestamp": payload["verified_at"],
    "event": "integrated_kafka_postgres_consumer_verified",
    "database_region": db_region,
    "kafka_region": kafka_region,
    "run_id": run_id,
    "consumer_group": group_id,
    "probe_idempotency_key": key or None,
    "delivered_messages": int(delivered),
    "probe_metrics": metrics,
}
with open(audit_path, "a", encoding="utf-8") as handle:
    handle.write(json.dumps(record, sort_keys=True) + "\n")
    handle.flush()
    import os
    os.fsync(handle.fileno())
print(json.dumps(payload, indent=2, sort_keys=True))
PY

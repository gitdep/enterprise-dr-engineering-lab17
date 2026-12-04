#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/../postgres/lib.sh"

wait_seconds="${P7X_REPLICATION_WAIT_SEC:-120}"
[[ "$wait_seconds" =~ ^[0-9]+$ ]] && (( wait_seconds > 0 )) || {
  echo "P7X_REPLICATION_WAIT_SEC must be a positive integer" >&2; exit 2;
}
assert_service_running pg-a
assert_service_running pg-b

role_a="$(psql_service pg-a -Atqc 'SELECT pg_is_in_recovery()')"
role_b="$(psql_service pg-b -Atqc 'SELECT pg_is_in_recovery()')"
if [[ "$role_a" == "f" && "$role_b" == "t" ]]; then
  primary=pg-a; standby=pg-b
elif [[ "$role_a" == "t" && "$role_b" == "f" ]]; then
  primary=pg-b; standby=pg-a
else
  echo "ERROR: expected exactly one primary and one standby (A=${role_a}, B=${role_b})." >&2
  exit 3
fi

echo "Installing dr_kafka consumer schema on current primary ${primary}; standby=${standby}."
psql_service "$primary" -f /opt/dr-lab/sql/kafka-consumer-schema.sql

for attempt in $(seq 1 "$wait_seconds"); do
  present="$(psql_service "$standby" -Atqc "SELECT to_regclass('dr_kafka.processed_events') IS NOT NULL AND to_regclass('dr_kafka.payment_effects') IS NOT NULL")"
  if [[ "$present" == "t" ]]; then
    echo "PASS: dr_kafka schema is visible on standby ${standby} after WAL replay."
    exit 0
  fi
  sleep 1
done

echo "ERROR: dr_kafka schema did not appear on standby ${standby} within ${wait_seconds}s." >&2
exit 4

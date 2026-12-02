#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"

service="${1:-pg-a}"
from_account="${2:-alice}"
to_account="${3:-merchant}"
amount_minor="${4:-12500}"
idempotency_key="${5:-lab-$(date -u +%Y%m%dT%H%M%SZ)-$RANDOM}"

if [[ ! "$amount_minor" =~ ^[1-9][0-9]*$ ]]; then
  echo "amount_minor must be a positive integer." >&2; exit 2
fi
if [[ ! "$idempotency_key" =~ ^[A-Za-z0-9._:-]{1,120}$ ]]; then
  echo "idempotency key contains unsupported characters." >&2; exit 2
fi

assert_service_running "$service"
assert_primary "$service"
psql_service "$service" -v key="$idempotency_key" -v from_account="$from_account" \
  -v to_account="$to_account" -v amount_minor="$amount_minor" \
  -f /opt/dr-lab/sql/write-transfer.sql

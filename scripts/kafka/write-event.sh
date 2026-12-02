#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
IFS=$'\t' read -r bootstrap default_topic broker_service <<<"$(p5_region)"
topic="${P5_TOPIC:-$default_topic}"
region_name="${P5_REGION:-A}"
if [[ "$region_name" == "B" && "${P5_CONFIRM_B_WRITES:-NO}" != "YES" ]]; then
  echo "Refusing Region B writes. Fence Region A producers independently, then set P5_CONFIRM_B_WRITES=YES." >&2
  exit 2
fi
args=(--bootstrap-servers "$bootstrap" --topic "$topic" \
  --count "${P5_COUNT:-1}" --account-id "${P5_ACCOUNT_ID:-alice}" \
  --amount-minor "${P5_AMOUNT_MINOR:-12500}" --currency "${P5_CURRENCY:-VND}")
if [[ -n "${P5_IDEMPOTENCY_KEY:-}" ]]; then
  args+=(--idempotency-key "$P5_IDEMPOTENCY_KEY")
fi
p5_compose exec -T kafka-tools python -m app produce "${args[@]}"
printf 'Region=%s topic=%s\n' "$region_name" "$topic"

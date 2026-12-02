#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
IFS=$'\t' read -r bootstrap default_topic broker_service <<<"$(p5_region)"
topic="${P5_TOPIC:-$default_topic}"
group="${P5_GROUP_ID:-dr-ledger-consumer}"
mode="${P5_REPLAY_MODE:-earliest}"
args=(--bootstrap-server "$bootstrap" --group "$group" --topic "$topic")
case "$mode" in
  earliest) args+=(--to-earliest) ;;
  latest) args+=(--to-latest) ;;
  shift)
    : "${P5_SHIFT_BY:?Set P5_SHIFT_BY to a signed offset shift}"
    args+=(--shift-by "$P5_SHIFT_BY")
    ;;
  *) echo "P5_REPLAY_MODE must be earliest, latest or shift" >&2; exit 2 ;;
esac
printf 'WARNING: stop all consumers in group %s before resetting offsets.\n' "$group"
printf 'Region %s, topic %s. Default is dry-run; set P5_EXECUTE=1 to apply.\n' "${P5_REGION:-A}" "$topic"
if [[ "${P5_EXECUTE:-0}" == "1" ]]; then
  args+=(--execute)
fi
p5_compose exec -T "$broker_service" /opt/kafka/bin/kafka-consumer-groups.sh "${args[@]}"

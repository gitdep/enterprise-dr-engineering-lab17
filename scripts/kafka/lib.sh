#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
P5_DIR="$ROOT_DIR/deploy/kafka"
P5_ENV_FILE="$P5_DIR/.env"
P5_COMPOSE_FILE="$P5_DIR/compose.yaml"
P5_PROJECT="dr-kafka-multiregion"

p5_compose() {
  docker compose --project-name "$P5_PROJECT" --env-file "$P5_ENV_FILE" -f "$P5_COMPOSE_FILE" "$@"
}

p5_require_docker() {
  command -v docker >/dev/null 2>&1 || { echo "ERROR: docker CLI not found" >&2; exit 1; }
  docker info >/dev/null 2>&1 || { echo "ERROR: Docker daemon is not reachable" >&2; exit 1; }
}

p5_ensure_env() {
  if [[ ! -f "$P5_ENV_FILE" ]]; then
    cp "$P5_DIR/.env.example" "$P5_ENV_FILE"
    chmod 600 "$P5_ENV_FILE"
    echo "Created $P5_ENV_FILE. Replace the local-only passwords before use."
  fi
}

p5_region() {
  local region="${P5_REGION:-A}"
  case "$region" in
    A) printf 'kafka-a:9092\tdr.events.payments\tkafka-a\n' ;;
    B) printf 'kafka-b:9092\tA.dr.events.payments\tkafka-b\n' ;;
    *) echo "P5_REGION must be A or B (received: $region)" >&2; return 2 ;;
  esac
}

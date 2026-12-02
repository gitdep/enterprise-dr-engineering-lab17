#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p5_require_docker
p5_ensure_env
p5_compose exec -T kafka-tools python -m app verify

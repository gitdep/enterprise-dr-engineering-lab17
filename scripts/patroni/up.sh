#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
p4_compose up -d --build
printf '\nPhase 4 stack started. Wait for Patroni bootstrap, then run make p4-status.\n'
printf 'HAProxy PostgreSQL endpoint: localhost:15433\nHAProxy stats: http://localhost:18404/stats\n'

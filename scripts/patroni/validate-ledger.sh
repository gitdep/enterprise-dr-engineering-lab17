#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
node="${P4_CLIENT_NODE:-patroni-a}"
p4_compose exec -T -e "PGPASSWORD=${PATRONI_APP_PASSWORD}" "$node" \
  psql -X -h haproxy -p 5432 -U dr_app -d dr_lab -v ON_ERROR_STOP=1 \
  -f /opt/dr-lab/sql/ledger-validation.sql

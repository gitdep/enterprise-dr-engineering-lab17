#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
p4_require_docker
p4_prepare_env
node="${P4_CLIENT_NODE:-patroni-a}"
key="${P4_MARKER:-phase4-$(date -u +%Y%m%dT%H%M%SZ)}"
from="${P4_FROM:-alice}"
to="${P4_TO:-merchant}"
amount="${P4_AMOUNT_MINOR:-12500}"
p4_compose exec -T -e "PGPASSWORD=${PATRONI_APP_PASSWORD}" "${node}" \
  psql -X -h haproxy -p 5432 -U dr_app -d dr_lab -v ON_ERROR_STOP=1 \
  -v key="${key}" -v from_account="${from}" -v to_account="${to}" \
  -v amount_minor="${amount}" -f /opt/dr-lab/sql/write-transfer.sql

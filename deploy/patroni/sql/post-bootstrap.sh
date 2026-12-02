#!/usr/bin/env bash
set -Eeuo pipefail

connection_uri="${1:?Patroni must pass the bootstrap connection URI}"
: "${PATRONI_APP_PASSWORD:?PATRONI_APP_PASSWORD is required}"

psql "${connection_uri}" -v ON_ERROR_STOP=1 \
  -v app_password="${PATRONI_APP_PASSWORD}" \
  -f /opt/dr-lab/post-bootstrap.sql

psql "${connection_uri}" -d dr_lab -v ON_ERROR_STOP=1 \
  -f /opt/dr-lab/02-ledger-schema.sql

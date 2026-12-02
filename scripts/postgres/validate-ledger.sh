#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:-pg-a}"
assert_service_running "$service"
psql_service "$service" -f /opt/dr-lab/sql/ledger-validation.sql

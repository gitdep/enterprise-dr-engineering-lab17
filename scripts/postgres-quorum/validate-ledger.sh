#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:-$(qcurrent_primary)}"
qassert_running "$service"
qassert_sql_file "$service" ledger-validation.sql
qpsql_admin "$service" -f "${QSQL_DIR}/ledger-validation.sql"

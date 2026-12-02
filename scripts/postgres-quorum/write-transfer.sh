#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:-pg-a}"
from_account="${2:-alice}"
to_account="${3:-merchant}"
amount_minor="${4:-12500}"
key="${5:-phase3-$(date -u +%Y%m%dT%H%M%SZ)}"

qassert_primary "$service"
qassert_quorum "$service" 1
qassert_sql_file "$service" write-transfer.sql
login="$(qpsql_admin "$service" -Atqc "SELECT rolcanlogin FROM pg_roles WHERE rolname='dr_app'")"
[[ "$login" == "t" ]] || { echo "ERROR: dr_app is NOLOGIN; restore quorum and explicitly enable writes first." >&2; exit 10; }
[[ "$amount_minor" =~ ^[0-9]+$ ]] && (( amount_minor > 0 )) || { echo "ERROR: amount_minor must be a positive integer." >&2; exit 11; }

qpsql_app "$service" -v key="$key" -v from_account="$from_account" -v to_account="$to_account" -v amount_minor="$amount_minor" \
  -f "${QSQL_DIR}/write-transfer.sql"

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:-$(qcurrent_primary)}"
qassert_primary "$service"
qassert_quorum "$service" 1

# ALTER ROLE is committed with synchronous_commit=on. This command will not
# succeed until a listed synchronous standby has durably flushed the change.
qpsql_admin "$service" -c "ALTER ROLE dr_app LOGIN; ALTER ROLE dr_app SET synchronous_commit = on;"
login="$(qpsql_admin "$service" -Atqc "SELECT rolcanlogin FROM pg_roles WHERE rolname='dr_app'")"
[[ "$login" == "t" ]] || { echo "ERROR: dr_app LOGIN did not become effective." >&2; exit 70; }
echo "dr_app writes enabled on ${service}; at least one synchronous quorum standby is connected."

#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
service="${1:-$(qcurrent_primary)}"
qassert_primary "$service"

sync_commit="$(qpsql_admin "$service" -Atqc 'SHOW synchronous_commit')"
sync_names="$(qpsql_admin "$service" -Atqc 'SHOW synchronous_standby_names')"
role_config="$(qpsql_admin "$service" -Atqc "SELECT COALESCE(array_to_string(rolconfig, ','), '') FROM pg_roles WHERE rolname='dr_app'")"

[[ "$sync_commit" == "on" ]] || {
  echo "ERROR: server synchronous_commit is '${sync_commit}', expected 'on'." >&2
  exit 91
}
[[ "$sync_names" == "ANY 1 (pg_b, pg_c)" || "$sync_names" == "ANY 1 (pg_a, pg_c)" || "$sync_names" == "ANY 1 (pg_a, pg_b)" ]] || {
  echo "ERROR: unexpected synchronous_standby_names='${sync_names}'." >&2
  exit 92
}
[[ "$role_config" == *"synchronous_commit=on"* ]] || {
  echo "ERROR: dr_app role default does not include synchronous_commit=on: ${role_config}" >&2
  exit 93
}

qassert_quorum "$service" 1
printf 'Synchronous policy verified on %s\n  synchronous_commit=%s\n  synchronous_standby_names=%s\n  dr_app.rolconfig=%s\n' \
  "$service" "$sync_commit" "$sync_names" "$role_config"

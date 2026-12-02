#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname "$0")/lib.sh"
primary="$(qcurrent_primary)"
qassert_quorum "$primary" "${REQUIRED_QUORUM_STANDBYS:-2}"
for service in pg-a pg-b pg-c; do
  qassert_running "$service"
  if [[ "$service" == "$primary" ]]; then
    qassert_primary "$service"
  else
    qassert_standby "$service"
    app="${service/pg-/pg_}"
    sender_count="$(qpsql_admin "$primary" -Atqc "SELECT COUNT(*) FROM pg_stat_replication WHERE application_name='${app}' AND state='streaming' AND sync_state='quorum'")"
    [[ "$sender_count" == "1" ]] || { echo "ERROR: ${app} is not a streaming quorum candidate." >&2; exit 82; }
  fi
done
"${ROOT_DIR}/scripts/postgres-quorum/validate-ledger.sh" "$primary"
echo "Topology validated: ${primary} primary, both other nodes streaming as quorum candidates, ledger valid."

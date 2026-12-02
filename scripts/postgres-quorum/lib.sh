#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="${ROOT_DIR}/deploy/postgres-quorum/compose.yaml"
# SQL files are bind-mounted into each PostgreSQL container at this path.
# Never pass host-side ROOT_DIR paths to psql running inside `docker compose exec`.
QSQL_DIR="/opt/dr-lab/sql"
STATE_DIR="${ROOT_DIR}/.dr-pg-quorum"
FENCE_DIR="${STATE_DIR}/fences"

if [[ -f "${ROOT_DIR}/deploy/postgres-quorum/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/deploy/postgres-quorum/.env"
  set +a
fi

COMPOSE=(docker compose -f "${COMPOSE_FILE}")
qcompose() { "${COMPOSE[@]}" "$@"; }

qassert_sql_file() {
  local service="$1" filename="$2"
  if ! qcompose exec -T "${service}" test -r "${QSQL_DIR}/${filename}"; then
    echo "ERROR: SQL file ${QSQL_DIR}/${filename} is not mounted/readable in ${service}." >&2
    echo "Check the ../postgres/sql:/opt/dr-lab/sql bind mount in ${COMPOSE_FILE}." >&2
    return 1
  fi
}

qpsql_admin() {
  local service="$1"; shift
  qcompose exec -T "${service}" psql -X -v ON_ERROR_STOP=1 \
    -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" "$@"
}

qpsql_app() {
  local service="$1"; shift
  qcompose exec -T -e "PGPASSWORD=${APP_PASSWORD:-local_only_app_password}" "${service}" \
    psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 \
    -U dr_app -d "${POSTGRES_DB:-dr_lab}" "$@"
}

qassert_running() {
  local service="$1"
  if ! qcompose ps --status running --services | grep -qx "${service}"; then
    echo "ERROR: ${service} is not running." >&2
    return 1
  fi
}

qassert_primary() {
  local service="$1" recovery
  qassert_running "${service}"
  recovery="$(qpsql_admin "${service}" -Atqc 'SELECT pg_is_in_recovery()')"
  [[ "${recovery}" == "f" ]] || {
    echo "ERROR: ${service} is not primary (pg_is_in_recovery=${recovery})." >&2
    return 1
  }
}

qassert_standby() {
  local service="$1" recovery
  qassert_running "${service}"
  recovery="$(qpsql_admin "${service}" -Atqc 'SELECT pg_is_in_recovery()')"
  [[ "${recovery}" == "t" ]] || {
    echo "ERROR: ${service} is not a standby (pg_is_in_recovery=${recovery})." >&2
    return 1
  }
}

qcurrent_primary() {
  local service recovery found=""
  for service in pg-a pg-b pg-c; do
    if ! qcompose ps --status running --services | grep -qx "${service}"; then
      continue
    fi
    recovery="$(qpsql_admin "${service}" -Atqc 'SELECT pg_is_in_recovery()' 2>/dev/null || true)"
    if [[ "${recovery}" == "f" ]]; then
      if [[ -n "${found}" ]]; then
        echo "ERROR: multiple writable primaries detected: ${found} and ${service}." >&2
        return 2
      fi
      found="${service}"
    fi
  done
  [[ -n "${found}" ]] || { echo "ERROR: no writable primary found." >&2; return 3; }
  printf '%s\n' "${found}"
}

qassert_local_fence_evidence() {
  # Bash expands all right-hand sides in a `local` statement before applying
  # the assignments. With `set -u`, referencing ${service} in the same
  # statement that assigns service triggers an unbound-variable failure.
  local service="$1"
  local record="${FENCE_DIR}/${service}.json"
  local current_container
  [[ -f "$record" ]] || {
    echo "ERROR: no local fence evidence for ${service}; refusing to rewind/reseed this old primary." >&2
    return 1
  }
  current_container="$(qcompose ps -aq "$service")"
  [[ -n "$current_container" ]] || {
    echo "ERROR: no stopped container exists for ${service}; local fence evidence cannot be matched." >&2
    return 1
  }
  python3 - "$record" "$service" "$current_container" <<'PYFENCE'
import json, pathlib, sys
record, expected_node, current_container = sys.argv[1:]
payload = json.loads(pathlib.Path(record).read_text())
if payload.get("node") != expected_node:
    raise SystemExit(f"ERROR: fence record node mismatch for {expected_node}.")
if payload.get("container_id") != current_container:
    raise SystemExit(f"ERROR: fence evidence for {expected_node} belongs to a different container instance.")
if not payload.get("verified_container_stopped") or not payload.get("application_role_disabled"):
    raise SystemExit(f"ERROR: fence evidence for {expected_node} is incomplete.")
PYFENCE
}

qassert_quorum() {
  local primary="$1" required="${2:-1}" count
  qassert_primary "${primary}"
  count="$(qpsql_admin "${primary}" -Atqc \
    "SELECT COUNT(*) FROM pg_stat_replication WHERE state = 'streaming' AND sync_state = 'quorum'")"
  if (( count < required )); then
    echo "ERROR: ${primary} has ${count} streaming quorum standby(s), requires ${required}." >&2
    return 1
  fi
  echo "Quorum ready: ${count} streaming candidate(s), required=${required}."
}

qwait_ready() {
  local service="$1" timeout_seconds="${2:-120}" attempt
  for attempt in $(seq 1 "$timeout_seconds"); do
    if qcompose exec -T "${service}" pg_isready -U "${POSTGRES_USER:-dr_admin}" -d "${POSTGRES_DB:-dr_lab}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "ERROR: ${service} did not become ready in ${timeout_seconds}s." >&2
  qcompose logs --tail=100 "${service}" >&2 || true
  return 1
}

qlsn_to_int() {
  python3 - "$1" <<'PY'
import sys
lsn = sys.argv[1]
hi, lo = lsn.split("/")
print((int(hi, 16) << 32) + int(lo, 16))
PY
}

qwait_replay_through() {
  local source="$1" target="$2" target_lsn="$3" timeout_seconds="${4:-120}" attempt reached
  qassert_primary "${source}"
  qassert_standby "${target}"
  for attempt in $(seq 1 "$timeout_seconds"); do
    reached="$(qpsql_admin "${target}" -Atqc \
      "SELECT CASE WHEN COALESCE(pg_last_wal_replay_lsn(), '0/0'::pg_lsn) >= '${target_lsn}'::pg_lsn THEN 'yes' ELSE 'no' END")"
    [[ "${reached}" == "yes" ]] && return 0
    sleep 1
  done
  echo "ERROR: ${target} did not replay through ${target_lsn} within ${timeout_seconds}s." >&2
  return 1
}

#!/usr/bin/env bash
set -Eeuo pipefail

: "${PGDATA:=/var/lib/postgresql/18/docker}"
: "${UPSTREAM_HOST:?UPSTREAM_HOST is required}"
: "${TARGET_FENCED:?TARGET_FENCED=YES must be set by the host-side fenced-target wrapper}"
: "${TARGET_APPLICATION_NAME:?TARGET_APPLICATION_NAME is required}"
: "${TARGET_REPLICATION_SLOT:?TARGET_REPLICATION_SLOT is required}"
: "${TARGET_QUORUM_STANDBY_NAMES:?TARGET_QUORUM_STANDBY_NAMES is required}"
: "${POSTGRES_USER:=dr_admin}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}"
: "${REPLICATION_USER:?REPLICATION_USER is required}"
: "${REPLICATION_PASSWORD:?REPLICATION_PASSWORD is required}"
export PGDATA

if [[ "${TARGET_FENCED}" != "YES" ]]; then
  echo "ERROR: TARGET_FENCED must be YES; refusing to modify a target data directory without host-side fencing verification." >&2
  exit 19
fi

if pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then
  echo "ERROR: target PostgreSQL is accepting connections; refusing pg_rewind." >&2
  exit 20
fi
if [[ ! -s "${PGDATA}/PG_VERSION" ]]; then
  echo "ERROR: target PGDATA is not initialized; pg_rewind requires an existing cluster." >&2
  exit 21
fi

upstream_recovery="$(PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -Atqc 'SELECT pg_is_in_recovery()')"
if [[ "${upstream_recovery}" != "f" ]]; then
  echo "ERROR: ${UPSTREAM_HOST} is not the current writable primary; refusing pg_rewind." >&2
  exit 22
fi

slot_state="$(PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -Atqc \
  "SELECT CASE WHEN active THEN 'active' ELSE 'inactive' END FROM pg_replication_slots WHERE slot_name = '${TARGET_REPLICATION_SLOT}'")"
if [[ "${slot_state}" == "active" ]]; then
  echo "ERROR: slot ${TARGET_REPLICATION_SLOT} is active; refusing to replace it." >&2
  exit 23
elif [[ "${slot_state}" == "inactive" ]]; then
  PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -v ON_ERROR_STOP=1 \
    -c "SELECT pg_drop_replication_slot('${TARGET_REPLICATION_SLOT}')" >/dev/null
fi

PGOPTIONS="-c synchronous_commit=local" PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_create_physical_replication_slot('${TARGET_REPLICATION_SLOT}')" >/dev/null

# The old primary is deliberately SIGKILLed by the local lab's fencing step.
# Its container PID namespace is gone, but postmaster.pid persists in the named
# volume. pg_rewind's default crash-recovery preflight starts postgres in
# single-user mode; that process refuses to start while the stale PID file exists.
# The host-side wrapper must first prove the target container is stopped, match
# signed-in-lab fence evidence to that container ID, and prove no running
# container mounts the target volume. Only then may this helper remove the stale
# postmaster.pid. Never copy this cleanup into production without real fencing.
pid_file="${PGDATA}/postmaster.pid"
if [[ -e "${pid_file}" ]]; then
  recorded_pid="$(sed -n '1p' "${pid_file}" | tr -d '[:space:]')"
  recorded_pgdata="$(sed -n '2p' "${pid_file}" | tr -d '\r')"
  if [[ ! "${recorded_pid}" =~ ^[0-9]+$ || "${recorded_pgdata}" != "${PGDATA}" ]]; then
    echo "ERROR: ${pid_file} does not look like a stale postmaster.pid for ${PGDATA}; refusing cleanup." >&2
    exit 24
  fi
  echo "[dr-lab] Removing stale postmaster.pid (recorded container PID=${recorded_pid}); host-side fencing was verified before this helper was invoked."
  rm -- "${pid_file}"
fi

echo "[dr-lab] Running pg_rewind: target=${PGDATA}, source=${UPSTREAM_HOST}, application_name=${TARGET_APPLICATION_NAME}"
PGPASSWORD="${POSTGRES_PASSWORD}" pg_rewind \
  --target-pgdata="${PGDATA}" \
  --source-server="host=${UPSTREAM_HOST} port=5432 user=${POSTGRES_USER} dbname=postgres" \
  --write-recovery-conf \
  --progress

escaped_password="$(printf '%s' "${REPLICATION_PASSWORD}" | sed 's/\\/\\\\/g; s/:/\\:/g')"
printf '%s:%s:*:%s:%s\n' "${UPSTREAM_HOST}" "5432" "${REPLICATION_USER}" "${escaped_password}" > "${PGDATA}/.pgpass"
chmod 0600 "${PGDATA}/.pgpass"

tmp_conf="${PGDATA}/postgresql.auto.conf.tmp"
grep -vE '^[[:space:]]*(primary_conninfo|primary_slot_name)[[:space:]]*=' "${PGDATA}/postgresql.auto.conf" > "${tmp_conf}" || true
mv "${tmp_conf}" "${PGDATA}/postgresql.auto.conf"
printf "primary_conninfo = 'host=%s port=5432 user=%s application_name=%s passfile=%s sslmode=disable'\n" \
  "${UPSTREAM_HOST}" "${REPLICATION_USER}" "${TARGET_APPLICATION_NAME}" "${PGDATA}/.pgpass" >> "${PGDATA}/postgresql.auto.conf"
printf "primary_slot_name = '%s'\n" "${TARGET_REPLICATION_SLOT}" >> "${PGDATA}/postgresql.auto.conf"
touch "${PGDATA}/standby.signal"
include_line="include_if_exists = '${PGDATA}/quorum.conf'"
if ! grep -Fq "${include_line}" "${PGDATA}/postgresql.conf"; then
  printf '\n%s\n' "${include_line}" >> "${PGDATA}/postgresql.conf"
fi
printf "synchronous_standby_names = '%s'\n" "${TARGET_QUORUM_STANDBY_NAMES}" > "${PGDATA}/quorum.conf"
chmod 0600 "${PGDATA}/quorum.conf" "${PGDATA}/postgresql.auto.conf"
echo "[dr-lab] pg_rewind complete; target is configured to follow ${UPSTREAM_HOST}."

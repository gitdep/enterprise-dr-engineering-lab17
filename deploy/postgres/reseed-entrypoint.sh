#!/usr/bin/env bash
set -Eeuo pipefail

: "${PGDATA:=/var/lib/postgresql/18/docker}"
: "${UPSTREAM_HOST:?UPSTREAM_HOST is required}"
: "${REPLICATION_USER:?REPLICATION_USER is required}"
: "${REPLICATION_PASSWORD:?REPLICATION_PASSWORD is required}"
: "${REPLICATION_SLOT:?REPLICATION_SLOT is required}"
: "${POSTGRES_USER:=dr_admin}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}"
export PGDATA

# This helper must only run while the target Region's PostgreSQL container is
# stopped. The host-side wrapper checks that precondition before invoking it.
if pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then
  echo "ERROR: a local PostgreSQL server is accepting connections; refusing to erase PGDATA." >&2
  exit 20
fi

until pg_isready -h "${UPSTREAM_HOST}" -p 5432 -U "${REPLICATION_USER}" >/dev/null 2>&1; do
  sleep 2
done

upstream_is_recovery="$(PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -Atqc 'SELECT pg_is_in_recovery()')"
if [[ "${upstream_is_recovery}" != "f" ]]; then
  echo "ERROR: upstream ${UPSTREAM_HOST} is not a writable primary; refusing re-seed." >&2
  exit 22
fi

# A previous failed attempt may have left an inactive slot with the same name.
# Drop only that inactive slot; never remove an active replication slot.
slot_state="$(PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -Atqc \
  "SELECT CASE WHEN active THEN 'active' ELSE 'inactive' END FROM pg_replication_slots WHERE slot_name = '${REPLICATION_SLOT}'")"
if [[ "${slot_state}" == "active" ]]; then
  echo "ERROR: replication slot ${REPLICATION_SLOT} is active; refusing to drop it." >&2
  exit 21
elif [[ "${slot_state}" == "inactive" ]]; then
  PGPASSWORD="${POSTGRES_PASSWORD}" psql -h "${UPSTREAM_HOST}" -U "${POSTGRES_USER}" -d postgres -v ON_ERROR_STOP=1 \
    -c "SELECT pg_drop_replication_slot('${REPLICATION_SLOT}')" >/dev/null
fi

mkdir -p "${PGDATA}"
find "${PGDATA}" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
chmod 0700 "${PGDATA}"

echo "[dr-lab] Re-seeding ${PGDATA} from current writer ${UPSTREAM_HOST}..."
PGPASSWORD="${REPLICATION_PASSWORD}" pg_basebackup \
  --host="${UPSTREAM_HOST}" \
  --port=5432 \
  --username="${REPLICATION_USER}" \
  --pgdata="${PGDATA}" \
  --format=plain \
  --wal-method=stream \
  --checkpoint=fast \
  --create-slot \
  --slot="${REPLICATION_SLOT}" \
  --write-recovery-conf \
  --progress \
  --verbose

escaped_password="$(printf '%s' "${REPLICATION_PASSWORD}" | sed 's/\\/\\\\/g; s/:/\\:/g')"
printf '%s:%s:*:%s:%s\n' "${UPSTREAM_HOST}" "5432" "${REPLICATION_USER}" "${escaped_password}" > "${PGDATA}/.pgpass"
chmod 0600 "${PGDATA}/.pgpass"

if [[ -n "${REPLICATION_APPLICATION_NAME:-}" ]]; then
  tmp_conf="${PGDATA}/postgresql.auto.conf.tmp"
  grep -vE '^[[:space:]]*primary_conninfo[[:space:]]*=' "${PGDATA}/postgresql.auto.conf" > "${tmp_conf}" || true
  mv "${tmp_conf}" "${PGDATA}/postgresql.auto.conf"
  printf "primary_conninfo = 'host=%s port=5432 user=%s application_name=%s passfile=%s sslmode=disable'\n" \
    "${UPSTREAM_HOST}" "${REPLICATION_USER}" "${REPLICATION_APPLICATION_NAME}" "${PGDATA}/.pgpass" >> "${PGDATA}/postgresql.auto.conf"
fi

# Optional Phase 3 quorum profile: basebackup copies the source configuration,
# so rewrite the candidate list for the target node before it is started.
if [[ -n "${TARGET_QUORUM_STANDBY_NAMES:-}" ]]; then
  include_line="include_if_exists = '${PGDATA}/quorum.conf'"
  if ! grep -Fq "${include_line}" "${PGDATA}/postgresql.conf"; then
    printf '\n%s\n' "${include_line}" >> "${PGDATA}/postgresql.conf"
  fi
  printf "synchronous_standby_names = '%s'\n" "${TARGET_QUORUM_STANDBY_NAMES}" > "${PGDATA}/quorum.conf"
  chmod 0600 "${PGDATA}/quorum.conf"
fi

echo "[dr-lab] Re-seed complete. standby.signal and recovery connection are configured."

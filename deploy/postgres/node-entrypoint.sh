#!/usr/bin/env bash
set -Eeuo pipefail

: "${PGDATA:=/var/lib/postgresql/18/docker}"
export PGDATA

if [[ "${PG_BOOTSTRAP_STANDBY:-false}" == "true" && ! -s "${PGDATA}/PG_VERSION" ]]; then
  : "${PRIMARY_HOST:?PRIMARY_HOST is required for standby bootstrap}"
  : "${REPLICATION_USER:?REPLICATION_USER is required for standby bootstrap}"
  : "${REPLICATION_PASSWORD:?REPLICATION_PASSWORD is required for standby bootstrap}"
  : "${REPLICATION_SLOT:?REPLICATION_SLOT is required for standby bootstrap}"

  echo "[dr-lab] Waiting for upstream ${PRIMARY_HOST}:5432..."
  until pg_isready -h "${PRIMARY_HOST}" -p 5432 -U "${REPLICATION_USER}" >/dev/null 2>&1; do
    sleep 2
  done

  mkdir -p "${PGDATA}"
  chmod 0700 "${PGDATA}"
  echo "[dr-lab] Taking base backup from ${PRIMARY_HOST} into ${PGDATA}..."
  PGPASSWORD="${REPLICATION_PASSWORD}" pg_basebackup \
    --host="${PRIMARY_HOST}" \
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

  # pg_basebackup -R writes standby.signal and primary_conninfo. Store the
  # password separately with restrictive permissions; do not put it in Git.
  escaped_password="$(printf '%s' "${REPLICATION_PASSWORD}" | sed 's/\\/\\\\/g; s/:/\\:/g')"
  printf '%s:%s:*:%s:%s\n' "${PRIMARY_HOST}" "5432" "${REPLICATION_USER}" "${escaped_password}" > "${PGDATA}/.pgpass"
  chmod 0600 "${PGDATA}/.pgpass"

  # A stable application_name is required because PostgreSQL matches
  # synchronous_standby_names against the standby's application_name.
  if [[ -n "${REPLICATION_APPLICATION_NAME:-}" ]]; then
    tmp_conf="${PGDATA}/postgresql.auto.conf.tmp"
    grep -vE '^[[:space:]]*primary_conninfo[[:space:]]*=' "${PGDATA}/postgresql.auto.conf" > "${tmp_conf}" || true
    mv "${tmp_conf}" "${PGDATA}/postgresql.auto.conf"
    printf "primary_conninfo = 'host=%s port=5432 user=%s application_name=%s passfile=%s sslmode=disable'\n" \
      "${PRIMARY_HOST}" "${REPLICATION_USER}" "${REPLICATION_APPLICATION_NAME}" "${PGDATA}/.pgpass" >> "${PGDATA}/postgresql.auto.conf"
  fi
fi

# Per-node synchronous quorum settings are kept in a node-local include file.
# pg-a deliberately boots without synchronous_standby_names so initdb and the
# initial schema/seed transaction can complete before pg-b/pg-c are available.
if [[ -n "${QUORUM_STANDBY_NAMES:-}" && -s "${PGDATA}/PG_VERSION" ]]; then
  # Do not create postgresql.conf before initdb on a fresh primary volume:
  # the official image expects PGDATA to be empty. Fresh pg-a receives this
  # include later through enable-quorum.sh after initdb has completed.
  include_line="include_if_exists = '${PGDATA}/quorum.conf'"
  if ! grep -Fq "${include_line}" "${PGDATA}/postgresql.conf"; then
    printf '\n%s\n' "${include_line}" >> "${PGDATA}/postgresql.conf"
  fi
  if [[ "${QUORUM_SYNC_ENABLED:-false}" == "true" ]]; then
    printf "synchronous_standby_names = '%s'\n" "${QUORUM_STANDBY_NAMES}" > "${PGDATA}/quorum.conf"
    chmod 0600 "${PGDATA}/quorum.conf"
  fi
fi

exec /usr/local/bin/docker-entrypoint.sh "$@"

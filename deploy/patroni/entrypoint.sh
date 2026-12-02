#!/usr/bin/env bash
set -Eeuo pipefail

: "${PATRONI_NAME:?PATRONI_NAME is required}"
: "${PATRONI_CONNECT_ADDRESS:?PATRONI_CONNECT_ADDRESS is required}"
: "${PATRONI_REST_ADDRESS:?PATRONI_REST_ADDRESS is required}"
: "${PATRONI_SUPERUSER_PASSWORD:?PATRONI_SUPERUSER_PASSWORD is required}"
: "${PATRONI_REPLICATION_PASSWORD:?PATRONI_REPLICATION_PASSWORD is required}"
: "${PATRONI_APP_PASSWORD:?PATRONI_APP_PASSWORD is required}"

umask 077
mkdir -p /run/patroni "${PGDATA:-/var/lib/postgresql/18/docker}"
envsubst < /etc/patroni/patroni.yml.tmpl > /run/patroni/patroni.yml
chmod 0600 /run/patroni/patroni.yml
exec "$@"

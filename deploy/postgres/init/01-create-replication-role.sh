#!/usr/bin/env bash
set -Eeuo pipefail

psql --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" \
  --set=ON_ERROR_STOP=1 \
  --set=replication_password="${REPLICATION_PASSWORD}" \
  --set=app_password="${APP_PASSWORD}" \
  --set=database_name="${POSTGRES_DB}" <<'EOSQL'
CREATE ROLE dr_repl WITH REPLICATION LOGIN PASSWORD :'replication_password';
CREATE ROLE dr_app WITH LOGIN PASSWORD :'app_password';
ALTER ROLE dr_app SET synchronous_commit = on;
GRANT CONNECT ON DATABASE :"database_name" TO dr_app;
EOSQL

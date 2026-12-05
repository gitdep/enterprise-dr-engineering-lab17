docker compose \
  --env-file deploy/postgres/.env \
  -f deploy/postgres/compose.yaml \
  exec -T pg-a sh -lc '
    test -n "${REPLICATION_PASSWORD:-}" \
      && echo "REPLICATION_PASSWORD_PRESENT=yes" \
      || { echo "REPLICATION_PASSWORD_PRESENT=no"; exit 1; }

    echo "===== BASEBACKUP TOOL ====="
    pg_basebackup --version
  '

docker compose \
  --env-file deploy/postgres/.env \
  -f deploy/postgres/compose.yaml \
  exec -T pg-a \
  psql -U dr_admin -d dr_lab -Atqc "
    SELECT rolname, rolcanlogin, rolreplication
    FROM pg_roles
    WHERE rolname='dr_repl';
  "

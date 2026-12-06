docker run --rm \
  --network none \
  --entrypoint sh \
  dr-production-phase10-postgres-tools:18.7-lab \
  -lc '
    echo "===== POSTGRESQL SERVER TOOLS ====="
    command -v pg_ctl
    pg_ctl --version
    command -v postgres
    postgres --version

    echo "===== BACKUP VERIFICATION TOOL ====="
    pg_verifybackup --version
  '

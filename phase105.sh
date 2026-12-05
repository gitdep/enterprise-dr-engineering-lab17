echo "===== HOST BACKUP ARTIFACTS ====="
find .dr-phase10/backups -mindepth 1 -maxdepth 3 -print 2>/dev/null

echo "===== CONTAINER TEMP ARTIFACTS ====="
docker compose \
  --env-file deploy/postgres/.env \
  -f deploy/postgres/compose.yaml \
  exec -T pg-a sh -lc '
    find /tmp -maxdepth 1 \
      \( -name "dr-phase10-basebackup-*" \
      -o -name "dr-phase10-pgpass-*" \) -print
  '

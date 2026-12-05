echo "===== HOST DISK CAPACITY ====="
df -h .
df -h ~/Downloads

echo "===== DOCKER DISK USAGE ====="
docker system df

echo "===== POSTGRES IMAGE ====="
docker image inspect enterprise-dr-postgres:18.7-lab \
  --format 'Image={{.Id}} Size={{.Size}}'

echo "===== POSTGRES CURRENT STATE ====="
python3.12 -m scripts.phase10.cli inspect-postgres

echo "===== POSTGRES BACKUP PREREQUISITES ====="
docker compose \
  --env-file deploy/postgres/.env \
  -f deploy/postgres/compose.yaml \
  exec -T pg-a sh -lc '
    set -eu

    echo "--- PGDATA ---"
    echo "$PGDATA"
    du -sh "$PGDATA"

    echo "--- Available filesystem space ---"
    df -h "$PGDATA" /tmp

    echo "--- Replication password file ---"
    test -r "$PGPASSFILE"
    stat -c "mode=%a owner=%U group=%G" "$PGPASSFILE"

    echo "--- PostgreSQL utilities ---"
    pg_basebackup --version
    pg_verifybackup --version

    echo "BACKUP_PREREQUISITES=PASS"
  '

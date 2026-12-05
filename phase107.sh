set -euo pipefail

BACKUP=".dr-phase10/backups/20261204T141717Z-34fb7bdc/basebackup"
IMAGE="dr-production-phase10-postgres-tools:18.7-lab"
NAME="dr-phase10-restore-debug-2"

test -f "$BACKUP/backup_manifest"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "===== CREATE ISOLATED CONTAINER ====="
docker run -d \
  --name "$NAME" \
  --network none \
  --entrypoint sleep \
  "$IMAGE" infinity

echo "===== COPY EXISTING VERIFIED BACKUP ====="
docker exec "$NAME" mkdir -p /tmp/phase10-data
docker cp "$BACKUP/." "$NAME":/tmp/phase10-data/

echo "===== FIX OWNERSHIP AND PERMISSIONS ====="
docker exec -u root "$NAME" sh -lc '
  chown -R postgres:postgres /tmp/phase10-data
  chmod 700 /tmp/phase10-data
  stat -c "PGDATA owner=%U:%G mode=%a path=%n" /tmp/phase10-data
'

echo "===== PREPARE LOCAL HBA ====="
docker exec -u root "$NAME" sh -lc '
  printf "local all all trust\nhost all all 127.0.0.1/32 trust\nhost all all ::1/128 trust\n" \
    > /tmp/phase10-pg_hba.conf
  chown postgres:postgres /tmp/phase10-pg_hba.conf
  chmod 644 /tmp/phase10-pg_hba.conf
'

echo "===== VERIFY BACKUP ====="
docker exec -u postgres "$NAME" \
  pg_verifybackup /tmp/phase10-data

echo "===== START RESTORED POSTGRESQL ====="
if docker exec -u postgres "$NAME" sh -lc '
  pg_ctl \
    -D /tmp/phase10-data \
    -l /tmp/phase10-startup.log \
    -o "-c listen_addresses= -c unix_socket_directories=/tmp -c port=55432 -c hba_file=/tmp/phase10-pg_hba.conf" \
    -w start
'; then
  echo "RESTORE_START=PASS"
else
  echo "RESTORE_START=FAILED"
  docker exec "$NAME" sh -lc \
    'cat /tmp/phase10-startup.log 2>/dev/null || true'
  exit 1
fi

echo "===== RESTORE ACCEPTANCE QUERIES ====="
docker exec -u postgres "$NAME" \
  psql -h /tmp -p 55432 -U postgres -d postgres \
  -X -A -F '|' \
  -c "SELECT current_database(), pg_is_in_recovery(), (pg_control_system()).system_identifier;"

echo "===== RESTORE PROCESS STATUS ====="
docker exec -u postgres "$NAME" \
  pg_ctl -D /tmp/phase10-data status

echo "RESTORE_SMOKE=PASS"

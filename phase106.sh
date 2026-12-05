cd ~/Downloads/enterprise-dr-engineering-lab17

set -u

BACKUP_DIR=".dr-phase10/backups/20261204T141717Z-34fb7bdc/basebackup"
IMAGE="dr-production-phase10-postgres-tools:18.7-lab"
CONTAINER="dr-phase10-restore-debug-$(date +%s)"

cleanup() {
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "===== VERIFY INPUTS ====="
test -f "$BACKUP_DIR/backup_manifest"
docker image inspect "$IMAGE" >/dev/null

echo "===== CREATE ISOLATED CONTAINER ====="
docker create \
  --name "$CONTAINER" \
  --network none \
  --entrypoint sh \
  "$IMAGE" \
  -c 'while :; do sleep 3600; done'

docker start "$CONTAINER"

echo "===== COPY BACKUP ====="
docker exec "$CONTAINER" mkdir -p /tmp/phase10-data

docker cp \
  "$BACKUP_DIR/." \
  "$CONTAINER:/tmp/phase10-data/"

echo "===== PERMISSIONS AND LOCAL HBA ====="
docker exec --user 0 "$CONTAINER" sh -lc '
  chown -R postgres:postgres /tmp/phase10-data

  printf "local all all trust\n" > /tmp/phase10-pg_hba.conf

  chown postgres:postgres /tmp/phase10-pg_hba.conf
  chmod 0600 /tmp/phase10-pg_hba.conf
'

echo "===== VERIFY BACKUP AGAIN ====="
docker exec --user postgres "$CONTAINER" \
  pg_verifybackup /tmp/phase10-data

echo "===== START RESTORED POSTGRESQL WITH LOGGING ====="

if docker exec --user postgres "$CONTAINER" \
  pg_ctl \
    -D /tmp/phase10-data \
    -l /tmp/phase10-startup.log \
    -o "-c listen_addresses='' -c unix_socket_directories=/tmp -c port=55432 -c hba_file=/tmp/phase10-pg_hba.conf" \
    -w start
then
  echo "RESTORE_START=PASS"

  echo "===== QUERY RESTORED DATABASE ====="

  docker exec --user postgres "$CONTAINER" \
    psql \
      -h /tmp \
      -p 55432 \
      -U dr_admin \
      -d dr_lab \
      -Atqc "
        SELECT
          current_database(),
          pg_is_in_recovery(),
          (SELECT system_identifier::text FROM pg_control_system());
      "
else
  echo "RESTORE_START=FAILED"

  echo "===== POSTGRESQL STARTUP LOG ====="

  docker exec "$CONTAINER" sh -lc '
    if [ -f /tmp/phase10-startup.log ]; then
      cat /tmp/phase10-startup.log
    else
      echo "Startup log not found"
    fi
  '

  echo "===== RELEVANT RESTORED CONFIGURATION ====="

  docker exec "$CONTAINER" sh -lc '
    grep -nE "^[[:space:]]*(data_directory|hba_file|ident_file|external_pid_file|unix_socket_directories|shared_preload_libraries|include|include_dir|include_if_exists|ssl|archive_mode|archive_command)[[:space:]]*=" \
      /tmp/phase10-data/postgresql.conf || true
  '

  exit 1
fi

echo "===== RESTORE DIAGNOSTIC COMPLETE ====="

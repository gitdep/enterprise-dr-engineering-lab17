cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh

echo "===== REPLICATION PASSWORD CONFIGURED ====="
if [[ -n "${REPLICATION_PASSWORD:-}" ]]; then
  echo "REPLICATION_PASSWORD=PRESENT"
else
  echo "REPLICATION_PASSWORD=MISSING"
fi

echo
echo "===== DR_REPL ROLE ====="
psql_service pg-b -x -c "
SELECT rolname, rolcanlogin, rolreplication
FROM pg_roles
WHERE rolname = 'dr_repl';
"

echo
echo "===== REVERSE REPLICATION SLOT ====="
psql_service pg-b -x -c "
SELECT slot_name, slot_type, active, restart_lsn
FROM pg_replication_slots
WHERE slot_name = 'region_a_reverse_slot';
"

echo
echo "===== PG-A VOLUME STATE ====="
docker run --rm --network none \
  --entrypoint bash \
  -v enterprise-dr-pg-lab-a:/mnt:ro \
  postgres:18.7-bookworm -ec '
    if [[ -s /mnt/18/docker/PG_VERSION ]]; then
      echo "PG_VERSION=PRESENT"
    else
      echo "PG_VERSION=MISSING"
    fi
    if [[ -f /mnt/18/docker/standby.signal ]]; then
      echo "STANDBY_SIGNAL=PRESENT"
    else
      echo "STANDBY_SIGNAL=MISSING"
    fi
    find /mnt/18/docker -mindepth 1 -maxdepth 1 -print | head -20
  '

cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== POSTGRES COMPOSE SERVICES ====="

docker compose \
  -f deploy/postgres/compose.yaml \
  config --services

echo
echo "===== RESEED SERVICE DEFINITIONS ====="

grep -n -B 10 -A 55 \
  -E 'reseed-b-from-a|pg-a:|pg-b:' \
  deploy/postgres/compose.yaml

echo
echo "===== POSTGRES LIBRARY ====="

sed -n '1,220p' scripts/postgres/lib.sh

echo
echo "===== CURRENT PRIMARY B ====="

docker exec enterprise-dr-pg-lab-pg-b-1 \
  psql -U dr_admin -d dr_lab -X \
  -c "SELECT pg_is_in_recovery(), pg_current_wal_flush_lsn();"

cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh

echo "===== ADMIN CONNECTION TO PG-A ====="

docker exec enterprise-dr-pg-lab-pg-a-1 \
  psql -U "${POSTGRES_USER:-dr_admin}" \
       -d "${POSTGRES_DB:-dr_lab}" \
       -X -v ON_ERROR_STOP=1 \
       -c "SELECT current_user, current_database(), pg_is_in_recovery();"

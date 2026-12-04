source scripts/postgres/lib.sh

PG_IMAGE="$(docker inspect \
  --format '{{.Config.Image}}' \
  enterprise-dr-pg-lab-pg-b-1)"

docker run --rm \
  --network enterprise-dr-pg-lab-net \
  -e PGPASSWORD="$POSTGRES_PASSWORD" \
  --entrypoint psql \
  "$PG_IMAGE" \
  -h pg-b -p 5432 \
  -U "${POSTGRES_USER:-dr_admin}" \
  -d postgres \
  -X -A -t \
  -c "SELECT current_user, pg_is_in_recovery();"

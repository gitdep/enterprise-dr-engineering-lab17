cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh

PG_IMAGE="$(docker inspect \
  --format '{{.Config.Image}}' \
  enterprise-dr-pg-lab-pg-a-1)"

if [ -z "${APP_PASSWORD:-}" ]; then
  echo "ERROR: APP_PASSWORD is not loaded"
  exit 1
fi

for host in pg-a pg-b; do
  echo
  echo "===== AUTH TEST: $host ====="

  if docker run --rm \
    --network enterprise-dr-pg-lab-net \
    -e PGPASSWORD="$APP_PASSWORD" \
    --entrypoint psql \
    "$PG_IMAGE" \
    -h "$host" -p 5432 \
    -U dr_app -d dr_lab \
    -X -A -t \
    -c "SELECT current_user, current_database(), pg_is_in_recovery();"
  then
    echo "AUTH: PASS"
  else
    echo "AUTH: FAIL"
  fi
done

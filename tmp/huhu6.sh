cd ~/Downloads/enterprise-dr-engineering-lab17

# Dùng đúng PostgreSQL image đang chạy, không cần đoán image tag
PG_IMAGE="$(docker inspect \
  --format '{{.Config.Image}}' \
  enterprise-dr-pg-lab-pg-a-1)"

echo "PostgreSQL client image: $PG_IMAGE"

for host in pg-a pg-b; do
  echo
  echo "===== TEST DEFAULT PASSWORD: $host ====="

  if docker run --rm \
    --network enterprise-dr-pg-lab-net \
    -e PGPASSWORD=local_only_app_password \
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

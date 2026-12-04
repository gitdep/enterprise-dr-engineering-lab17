cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh
source scripts/kafka/lib.sh

echo "===== TEST DEFAULT PASSWORD ON PG-A ====="

docker exec \
  -e PGPASSWORD=local_only_app_password \
  dr-kafka-tools \
  bash -lc 'pg_isready -h pg-a -p 5432 -U dr_app -d dr_lab'

docker exec \
  -e PGPASSWORD=local_only_app_password \
  dr-kafka-tools \
  bash -lc 'psql -h pg-a -p 5432 -U dr_app -d dr_lab -Atc "SELECT current_user, current_database();"'

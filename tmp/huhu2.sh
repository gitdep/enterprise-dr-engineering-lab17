cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh
source scripts/kafka/lib.sh

echo "===== POSTGRES INIT HISTORY ====="

for container in enterprise-dr-pg-lab-pg-a-1 enterprise-dr-pg-lab-pg-b-1; do
  echo "--- $container ---"
  docker logs "$container" 2>&1 \
    | grep -Ei 'Skipping initialization|running .*docker-entrypoint-initdb.d|init process complete|database directory appears' \
    | tail -n 15 || true
done

echo
echo "===== SAMPLE ENV CONFIGURATION ====="

grep -n '^APP_PASSWORD=' deploy/postgres/.env.example || true

echo
echo "===== TEST DEFAULT INITIALIZATION CREDENTIAL ====="

candidate_password="local_only_app_password"

for host in pg-a pg-b; do
  echo "--- $host ---"

  database_url="$(
    python3 - "$candidate_password" "$host" <<'PY'
from urllib.parse import quote
import sys

password, host = sys.argv[1:]
print(
    f"postgresql://dr_app:{quote(password, safe='')}"
    f"@{host}:5432/dr_lab"
)
PY
  )"

  if p5_compose run --rm -T --no-deps \
    -e "DATABASE_URL=${database_url}" \
    kafka-tools-pg \
    python -c '
import os
import psycopg

try:
    with psycopg.connect(
        os.environ["DATABASE_URL"],
        connect_timeout=5
    ) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT current_user, pg_is_in_recovery()"
            )
            print("AUTH_OK:", cur.fetchone())
except Exception as exc:
    print("AUTH_FAIL:", type(exc).__name__)
    raise SystemExit(1)
'
  then
    echo "DEFAULT_CREDENTIAL_ACCEPTED: $host"
  else
    echo "DEFAULT_CREDENTIAL_REJECTED: $host"
  fi
done

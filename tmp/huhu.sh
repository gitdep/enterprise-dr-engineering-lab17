set -euo pipefail

source scripts/postgres/lib.sh
source scripts/kafka/lib.sh

if [[ ! -f "$P5_ENV_FILE" ]]; then
  echo "ERROR: Kafka env file missing: $P5_ENV_FILE"
  exit 1
fi

effective_password="${APP_PASSWORD:-local_only_app_password}"
effective_db="${POSTGRES_DB:-dr_lab}"

echo
echo "===== 1. CURRENT HOST CREDENTIAL CONFIGURATION ====="

if [[ -n "${APP_PASSWORD:-}" ]]; then
  echo "APP_PASSWORD: PRESENT"
else
  echo "APP_PASSWORD: USING SCRIPT DEFAULT"
fi

echo "POSTGRES_DB: $effective_db"

echo
echo "===== 2. COMPARE POSTGRES CONTAINER ENVIRONMENT ====="

export P7X_EFFECTIVE_APP_PASSWORD="$effective_password"
export P7X_EFFECTIVE_DB="$effective_db"

python3 <<'PY'
import json
import os
import subprocess

expected_password = os.environ["P7X_EFFECTIVE_APP_PASSWORD"]
expected_db = os.environ["P7X_EFFECTIVE_DB"]

for name in [
    "enterprise-dr-pg-lab-pg-a-1",
    "enterprise-dr-pg-lab-pg-b-1",
]:
    try:
        raw = subprocess.check_output(
            ["docker", "inspect", name],
            text=True,
        )
        container = json.loads(raw)[0]
        env = {}

        for item in container["Config"].get("Env", []):
            if "=" in item:
                key, value = item.split("=", 1)
                env[key] = value

        print(name)
        print(
            "  APP_PASSWORD matches current config:",
            env.get("APP_PASSWORD") == expected_password,
        )
        print(
            "  POSTGRES_DB matches current config:",
            env.get("POSTGRES_DB") == expected_db,
        )

    except Exception as exc:
        print(name, "INSPECT_ERROR:", str(exc))
        raise
PY

echo
echo "===== 3. CHECK DR_APP ROLE METADATA ====="

for service in pg-a pg-b; do
  echo "--- $service ---"

  psql_service "$service" -Atqc "
    SELECT
      current_database(),
      pg_is_in_recovery(),
      COALESCE(
        (
          SELECT rolcanlogin::text
          FROM pg_roles
          WHERE rolname = 'dr_app'
        ),
        'ROLE_NOT_FOUND'
      );
  "
done

echo
echo "===== 4. TEST APP CREDENTIAL AGAINST A AND B ====="

for host in pg-a pg-b; do
  echo "--- Authentication probe: $host ---"

  database_url="$(
    python3 - "$effective_password" "$host" "$effective_db" <<'PY'
from urllib.parse import quote
import sys

password, host, database = sys.argv[1:]
print(
    f"postgresql://dr_app:{quote(password, safe='')}"
    f"@{host}:5432/{database}"
)
PY
  )"

  p5_compose run --rm -T --no-deps \
    -e "DATABASE_URL=${database_url}" \
    kafka-tools-pg \
    python -c '
import os
import psycopg

with psycopg.connect(
    os.environ["DATABASE_URL"],
    connect_timeout=5
) as connection:
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT current_user, current_database(),
                   pg_is_in_recovery()
        """)
        print("AUTH_OK:", cursor.fetchone())
'
done

echo
echo "===== DIAGNOSTIC COMPLETE ====="

echo "===== SHELL SYNTAX ====="
bash -n scripts/postgres/reseed-b.sh
bash -n scripts/phase7/set-kafka-direction.sh

echo
echo "===== MM2 PROPERTY ESCAPING ====="
python3 - <<'PY'
from pathlib import Path

for line in Path("deploy/kafka/config/mm2.properties").read_text().splitlines():
    if ".topics =" in line:
        print(repr(line))
PY

echo
echo "===== KAFKA FAILBACK TESTS ====="
python3 -m unittest discover -s tests -p 'test_kafka_failback.py' -v

echo
echo "===== RESEED B GUARD ====="
sed -n '1,35p' scripts/postgres/reseed-b.sh

echo
echo "===== MAKE TARGET ====="
sed -n '62,75p' Makefile

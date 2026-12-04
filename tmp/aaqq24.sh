cd ~/Downloads/enterprise-dr-engineering-lab17

set -Eeuo pipefail

echo "===== 1. DIFF CHECK ====="
git diff --check

echo
echo "===== 2. SHELL SYNTAX ====="
bash -n scripts/phase7/set-kafka-direction.sh
bash -n scripts/postgres/failback-cutover.sh
bash -n scripts/postgres/reseed-b.sh

echo
echo "===== 3. KAFKA FAILBACK TESTS ====="
python3 -m unittest discover -s tests \
  -p 'test_kafka_failback.py' -v

echo
echo "===== 4. KAFKA LAG PROBE TESTS ====="
python3 -m unittest discover -s tests \
  -p 'test_kafka_lag_probe.py' -v

echo
echo "===== 5. PHASE 7 ORCHESTRATOR TESTS ====="
python3 -m unittest discover -s tests \
  -p 'test_phase7_orchestrator.py' -v

echo
echo "===== 6. CURRENT STATUS ====="
make p7x-status

echo
echo "===== 7. FAILBACK PREFLIGHT ====="
python3 scripts/phase7/orchestrator.py plan --target A

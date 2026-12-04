
echo "===== DR LIFECYCLE TEST ====="
sed -n '1,320p' tests/test_dr_lifecycle.py

echo
echo "===== POSTGRES LIFECYCLE SCRIPT ====="
sed -n '1,280p' scripts/postgres/test-lifecycle.sh

echo
echo "===== KAFKA LIFECYCLE SCRIPT ====="
sed -n '1,280p' scripts/kafka/test-lifecycle.sh


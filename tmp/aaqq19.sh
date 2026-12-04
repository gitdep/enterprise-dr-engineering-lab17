cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== POSTGRES RESEED SERVICE ====="
grep -n -A35 -B5 'reseed-b-from-a' deploy/postgres/compose.yaml

echo
echo "===== POSTGRES RESEED ENTRYPOINT ====="
find deploy/postgres -type f \
  -name '*reseed*' -o -name 'dr-reseed-entrypoint.sh'

echo
echo "===== MM2 FAILBACK RENDERER ====="
grep -Rni 'def render_mm2_config' deploy/kafka

echo
echo "===== MM2 CURRENT TOPIC POLICY ====="
grep -n -E 'replication.policy|replication.factor|topics|groups|enabled' \
  deploy/kafka/config/mm2.properties

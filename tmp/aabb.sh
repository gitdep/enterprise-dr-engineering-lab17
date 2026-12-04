cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== RESEED ENTRYPOINT LOCATION ====="
grep -Rni "dr-reseed-entrypoint.sh" deploy/postgres

echo
echo "===== RESEED ENTRYPOINT CONTENT ====="
find deploy/postgres -name '*reseed*' -type f

echo
echo "===== REVERSE CATCHUP SCRIPT ====="
cat scripts/postgres/wait-catchup-b-to-a.sh

echo
echo "===== EXISTING RESEED SCRIPT ====="
cat scripts/postgres/reseed-b.sh

echo
echo "===== CURRENT A CONTAINER STATE ====="
docker inspect --format \
  'status={{.State.Status}} running={{.State.Running}}' \
  enterprise-dr-pg-lab-pg-a-1

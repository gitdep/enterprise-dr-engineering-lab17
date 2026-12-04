cd ~/Downloads/enterprise-dr-engineering-lab17

source scripts/postgres/lib.sh

echo "===== STEP 1: CHECK B RUNNING ====="
assert_service_running pg-b
echo "B_RUNNING=PASS"

echo
echo "===== STEP 2: CHECK B PRIMARY ====="
assert_primary pg-b
echo "B_PRIMARY=PASS"

echo
echo "===== STEP 3: CHECK A STOPPED ====="
if compose ps --status running --services | grep -qx pg-a; then
  echo "A_RUNNING=YES"
else
  echo "A_RUNNING=NO"
fi

echo
echo "===== STEP 4: CHECK DESTINATION VOLUME ====="
docker volume inspect enterprise-dr-pg-lab-a \
  --format 'Name={{.Name}} Mountpoint={{.Mountpoint}}'

echo
echo "===== STEP 5: CHECK RESEED IMAGE ====="
docker image inspect enterprise-dr-postgres:18.7-lab \
  --format 'Image={{.Id}}'

echo
echo "===== STEP 6: CHECK VALIDATION SCRIPT ====="
sed -n '1,180p' scripts/postgres/validate-ledger.sh

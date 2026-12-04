
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== POSTGRES FILE INVENTORY ====="
find deploy/postgres -maxdepth 3 -type f -print | sort

echo
echo "===== DOCKERFILE ====="
sed -n '1,260p' deploy/postgres/Dockerfile

echo
echo "===== BOOTSTRAP AND PROMOTION LOGIC ====="
grep -RnE \
'PG_BOOTSTRAP_STANDBY|PRIMARY_HOST|pg_basebackup|pg_rewind|standby.signal|pg_promote|promote|initdb' \
deploy/postgres scripts/postgres


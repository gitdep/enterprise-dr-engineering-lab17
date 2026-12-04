cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== RESEED ENTRYPOINT ====="
sed -n '1,280p' deploy/postgres/reseed-entrypoint.sh

echo
echo "===== NODE ENTRYPOINT ====="
sed -n '1,280p' deploy/postgres/node-entrypoint.sh

echo
echo "===== POSTGRES UP SCRIPT ====="
sed -n '1,260p' scripts/postgres/up.sh

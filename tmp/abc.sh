cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== POSTGRES SCRIPTS ====="
ls -la scripts/postgres/

echo
echo "===== POSTGRES MAKE TARGETS ====="
grep -nE 'pg-(up|down|reseed|failover|failback)' Makefile

echo
echo "===== RESEED IMPLEMENTATION ====="
sed -n '1,260p' scripts/postgres/reseed-b.sh

echo
echo "===== POSTGRES FAILBACK RUNBOOK ====="
cat docs/postgres/03-failback-runbook.md

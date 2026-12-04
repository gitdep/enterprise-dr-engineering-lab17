cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PHASE 2 FAILOVER TARGET ====="
sed -n '50,70p' Makefile

echo
echo "===== POSTGRES FAILOVER RUNBOOK ====="
cat docs/postgres/02-failover-runbook.md

echo
echo "===== PHASE 7.3 MAKE TARGETS ====="
sed -n '370,398p' Makefile

echo
echo "===== KAFKA DIRECTION SCRIPT ====="
sed -n '1,260p' scripts/phase7/set-kafka-direction.sh

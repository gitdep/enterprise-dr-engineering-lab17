
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PHASE8 SCRIPT ====="
sed -n '1,240p' phase8.sh

echo
echo "===== PHASE7 CONTROLLER ====="
sed -n '1,320p' scripts/phase7/controller.py

echo
echo "===== PHASE7 ORCHESTRATOR ====="
sed -n '1,360p' scripts/phase7/orchestrator.py

echo
echo "===== PHASE7 POLICY ====="
cat config/phase7-policy.json

echo
echo "===== ADR 0018 ====="
cat docs/adr/0018-cross-layer-dr-orchestration.md

echo
echo "===== MAKEFILE PHASE7 TARGETS ====="
sed -n '330,410p' Makefile


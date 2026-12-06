cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PHASE 8 SOURCE FILES ====="
find scripts/phase8 -maxdepth 2 -type f -print | sort

echo
echo "===== MODELS ====="
sed -n '1,360p' scripts/phase8/models.py

echo
echo "===== STATE MACHINE ====="
sed -n '1,420p' scripts/phase8/state_machine.py

echo
echo "===== CLI ====="
sed -n '1,320p' scripts/phase8/cli.py

echo
echo "===== PHASE 8 TESTS ====="
sed -n '1,420p' tests/test_phase8_state_machine.py

echo
echo "===== MAKEFILE PHASE 8 TARGETS ====="
grep -n -i 'phase8\|p8' Makefile || true

echo
echo "===== GIT STATUS ====="
git status --short

echo
echo "===== GITIGNORE PHASE 8 ====="
grep -n 'phase8' .gitignore || true

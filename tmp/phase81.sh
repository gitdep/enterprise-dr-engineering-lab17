
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== DIFF SUMMARY ====="
git diff --stat

echo
echo "===== TRACKED FILE CHANGES ====="
git diff --name-status

echo
echo "===== UNTRACKED FILES ====="
git ls-files --others --exclude-standard

echo
echo "===== DIFF WHITESPACE VALIDATION ====="
git diff --check

echo
echo "===== PHASE 7 SOURCE LINE COUNTS ====="
wc -l \
  scripts/phase7/controller.py \
  scripts/phase7/orchestrator.py \
  scripts/phase7/validate.sh \
  tests/test_phase7_controller.py \
  tests/test_phase7_orchestrator.py


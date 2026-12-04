
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== CURRENT BRANCH ====="
git branch --show-current

echo
echo "===== CURRENT COMMIT ====="
git rev-parse --short HEAD

echo
echo "===== WORKTREE STATUS ====="
git status --short

echo
echo "===== PHASE 7 SOURCE FILES ====="
find scripts/phase7 -maxdepth 2 -type f -print | sort

echo
echo "===== PHASE 7 TEST FILES ====="
find tests -maxdepth 1 -type f -name '*phase7*' -print | sort

echo
echo "===== CURRENT PHASE 7 MAKE TARGETS ====="
grep -nE '^(p7|p7x|pg-|p5-)' Makefile

echo
echo "===== RUNTIME EVIDENCE FILES ====="
find .dr-phase7 -maxdepth 2 -type f -print 2>/dev/null | sort


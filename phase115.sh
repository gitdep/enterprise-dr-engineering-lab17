cd ~/Downloads/enterprise-dr-engineering-lab17 || exit 1

echo "========== CURRENT GIT STATUS =========="
git status --short --untracked-files=all

echo "========== PHASE 11 COMMIT =========="
git show --stat --oneline HEAD
git show --format= --name-status HEAD

echo "========== INSPECTION SCRIPT =========="
ls -la phase11.sh phase111.sh 2>/dev/null
git check-ignore -v phase111.sh 2>/dev/null || true

echo "========== PHASE 11 SCRIPT =========="
sed -n '1,260p' phase11.sh

echo "========== PHASE 11.1 SCRIPT =========="
sed -n '1,260p' phase111.sh 2>/dev/null

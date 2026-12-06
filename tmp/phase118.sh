cd ~/Downloads/enterprise-dr-engineering-lab17 || exit 1

echo "========== STAGED SCRIPT REVIEW =========="

git diff --cached --check

git diff --cached --stat

git diff --cached -- \
  phase111.sh \
  phase113.sh \
  phase114.sh \
  phase115.sh

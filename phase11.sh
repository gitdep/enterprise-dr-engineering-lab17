cd ~/Downloads/enterprise-dr-engineering-lab17 || exit 1

echo "========== REPOSITORY =========="
pwd
git status --short
git branch --show-current
git log -5 --oneline

echo "========== CURRENT CHANGES =========="
git diff --stat
git diff --cached --stat

echo "========== PROJECT FILE STRUCTURE =========="
find . -maxdepth 4 \
  \( -path './.git' \
     -o -path './.venv' \
     -o -path './.dr-phase10/backups' \
     -o -path './.dr-phase10/pitr' \
  \) -prune -o \
  -type f \
  \( -name '*.tf' \
     -o -name '*.yaml' \
     -o -name '*.yml' \
     -o -name '*.sh' \
     -o -name '*.py' \
     -o -name '*.sql' \
     -o -name 'Makefile' \
     -o -name 'README*' \
  \) -print | sort | sed -n '1,250p'

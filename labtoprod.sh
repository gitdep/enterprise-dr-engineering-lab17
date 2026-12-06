cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== REPOSITORY ====="
pwd

echo "===== CURRENT BRANCH ====="
git branch --show-current

echo "===== GIT STATUS ====="
git status --short

echo "===== REPOSITORY FILE INVENTORY ====="
find . -maxdepth 5 -type f \
  -not -path './.git/*' \
  -not -path '*/.terraform/*' \
  -not -path '*/node_modules/*' \
  -not -name '*.tfstate' \
  -not -name '*.tfstate.*' \
  -not -name '*kubeconfig*' \
  -not -name '*.pem' \
  | sort > /tmp/drp2-repository-inventory.txt

echo "===== INVENTORY OUTPUT ====="
sed -n '1,350p' /tmp/drp2-repository-inventory.txt

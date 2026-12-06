echo "========== GIT STATUS =========="
git status --short

echo "========== TERRAFORM VERSION =========="
terraform version

echo "========== SCRIPT SYNTAX =========="
bash -n scripts/phase11/validate_terraform_contract.sh

echo "========== PHASE 11.2 VALIDATION =========="
bash scripts/phase11/validate_terraform_contract.sh

echo "========== TERRAFORM FILES =========="

find infra -maxdepth 6 -type f \
  \( -name '*.tf' \
     -o -name '*.tfvars.example' \
     -o -name '*.backend.hcl.example' \
  \) -print 2>/dev/null | sort

echo "========== LOCAL TERRAFORM STATE FILES =========="

find . -maxdepth 6 -type f \
  \( -name 'terraform.tfstate' \
     -o -name 'terraform.tfstate.backup' \
  \) -print 2>/dev/null

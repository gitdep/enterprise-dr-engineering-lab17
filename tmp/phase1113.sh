for p in \
  infra/terraform/modules/multiregion-contract \
  infra/terraform/validation/phase11-2 \
  docs/phase11/11.2-terraform-infrastructure-abstraction.md \
  scripts/phase11/validate_terraform_contract.sh
do
  if [ -e "$p" ]; then
    echo "STOP: target already exists: $p"
  else
    echo "OK: new path: $p"
  fi
done

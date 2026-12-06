ZIP="$HOME/Downloads/phase11_2_terraform_abstraction.zip"
STAGE="$(mktemp -d)"

unzip -q "$ZIP" -d "$STAGE"

SRC="$STAGE/phase11_2_terraform_abstraction"

mkdir -p infra/terraform/modules
mkdir -p infra/terraform/validation
mkdir -p docs/phase11
mkdir -p scripts/phase11

cp -R "$SRC/infra/terraform/modules/multiregion-contract" \
  infra/terraform/modules/

cp -R "$SRC/infra/terraform/validation/phase11-2" \
  infra/terraform/validation/

cp "$SRC/docs/phase11/11.2-terraform-infrastructure-abstraction.md" \
  docs/phase11/

cp "$SRC/scripts/phase11/validate_terraform_contract.sh" \
  scripts/phase11/

chmod +x scripts/phase11/validate_terraform_contract.sh

rm -rf "$STAGE"

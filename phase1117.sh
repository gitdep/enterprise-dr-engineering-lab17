ZIP="$HOME/Downloads/phase11_3_region_provisioning.zip"
STAGE="$(mktemp -d)"

unzip -q "$ZIP" -d "$STAGE"
SRC="$STAGE/phase11_3_region_provisioning"

mkdir -p infra/terraform/modules
mkdir -p infra/terraform/validation
mkdir -p docs/phase11
mkdir -p scripts/phase11

cp -R "$SRC/infra/terraform/modules/region-host-bootstrap" \
  infra/terraform/modules/

cp -R "$SRC/infra/terraform/validation/phase11-3" \
  infra/terraform/validation/

cp "$SRC/docs/phase11/11.3-region-ab-environment-provisioning.md" \
  docs/phase11/

cp "$SRC/scripts/phase11/validate_region_bootstrap.sh" \
  scripts/phase11/

chmod +x scripts/phase11/validate_region_bootstrap.sh

rm -rf "$STAGE"

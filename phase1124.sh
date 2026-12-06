cd ~/Downloads/enterprise-dr-engineering-lab17

STAGE="$(mktemp -d)"

unzip -q \
  "$HOME/Downloads/phase11_3c_cloudinit_schema_fix.zip" \
  -d "$STAGE"

SRC="$STAGE/phase11_3c_cloudinit_fix"

diff -u \
  scripts/phase11/provision_multipass_region.sh \
  "$SRC/scripts/phase11/provision_multipass_region.sh"

cp "$SRC/scripts/phase11/provision_multipass_region.sh" \
  scripts/phase11/provision_multipass_region.sh

mkdir -p docs/phase11

cp "$SRC/docs/phase11/11.3C-cloud-init-schema-fix.md" \
  docs/phase11/

chmod +x scripts/phase11/provision_multipass_region.sh

rm -rf "$STAGE"

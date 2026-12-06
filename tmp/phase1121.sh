cd ~/Downloads/enterprise-dr-engineering-lab17

ZIP="$HOME/Downloads/phase11_3c_multipass_local.zip"
STAGE="$(mktemp -d)"

unzip -q "$ZIP" -d "$STAGE"
SRC="$STAGE/phase11_3c_multipass_local"

mkdir -p scripts/phase11 docs/phase11

cp "$SRC/scripts/phase11/provision_multipass_region.sh" \
   scripts/phase11/

cp "$SRC/docs/phase11/11.3C-local-multipass-provisioning.md" \
   docs/phase11/

chmod +x scripts/phase11/provision_multipass_region.sh

rm -rf "$STAGE"

bash -n scripts/phase11/provision_multipass_region.sh

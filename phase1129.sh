cd ~/Downloads/enterprise-dr-engineering-lab17

ZIP="$HOME/Downloads/phase11_4_zone2_migration.zip"
STAGE="$(mktemp -d)"

unzip -q "$ZIP" -d "$STAGE"
SRC="$STAGE/phase11_4_zone2_migration"

cp "$SRC/scripts/phase11/provision_region_b_zone2.sh" \
  scripts/phase11/

cp "$SRC/docs/phase11/11.4-network-baseline-and-zone-placement.md" \
  docs/phase11/

chmod +x scripts/phase11/provision_region_b_zone2.sh

rm -rf "$STAGE"

bash -n scripts/phase11/provision_region_b_zone2.sh

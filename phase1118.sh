cd ~/Downloads/enterprise-dr-engineering-lab17

STAGE="$(mktemp -d)"

unzip -q \
  "$HOME/Downloads/phase11_3_negative_test_fix.zip" \
  -d "$STAGE"

cp \
  "$STAGE/phase11_3_negative_test_fix/scripts/phase11/validate_region_bootstrap.sh" \
  scripts/phase11/validate_region_bootstrap.sh

chmod +x scripts/phase11/validate_region_bootstrap.sh

rm -rf "$STAGE"

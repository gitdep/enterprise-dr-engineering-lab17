cd ~/Downloads/enterprise-dr-engineering-lab17

ZIP="$HOME/Downloads/phase11_4d_guest_firewall.zip"
STAGE="$(mktemp -d)"

unzip -q "$ZIP" -d "$STAGE"
SRC="$STAGE/phase11_4d_guest_firewall"

mkdir -p scripts/phase11 docs/phase11

cp "$SRC/scripts/phase11/apply_guest_firewall.sh" \
  scripts/phase11/

cp "$SRC/docs/phase11/11.4D-guest-firewall.md" \
  docs/phase11/

chmod +x scripts/phase11/apply_guest_firewall.sh

rm -rf "$STAGE"

bash -n scripts/phase11/apply_guest_firewall.sh

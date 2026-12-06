cd ~/Downloads/enterprise-dr-engineering-lab17

STAGE="$(mktemp -d)"

unzip -q \
  "$HOME/Downloads/phase11_4d_guest_firewall_fix.zip" \
  -d "$STAGE"

SRC="$STAGE/phase11_4d_guest_firewall_fix"

diff -u \
  scripts/phase11/apply_guest_firewall.sh \
  "$SRC/scripts/phase11/apply_guest_firewall.sh"
cp "$SRC/scripts/phase11/apply_guest_firewall.sh" \
   scripts/phase11/apply_guest_firewall.sh

chmod +x scripts/phase11/apply_guest_firewall.sh

rm -rf "$STAGE"

bash -n scripts/phase11/apply_guest_firewall.sh

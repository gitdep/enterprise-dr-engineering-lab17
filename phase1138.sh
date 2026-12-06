cp "$SRC/scripts/phase11/apply_guest_firewall.sh" \
   scripts/phase11/apply_guest_firewall.sh

chmod +x scripts/phase11/apply_guest_firewall.sh

rm -rf "$STAGE"

bash -n scripts/phase11/apply_guest_firewall.sh

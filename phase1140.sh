echo "========== AWK IMPLEMENTATION =========="
grep -n -A2 -B2 'IPV6_SETTING' \
  scripts/phase11/apply_guest_firewall.sh

echo "========== BASH SYNTAX =========="
bash -n scripts/phase11/apply_guest_firewall.sh \
  && echo "BASH_SYNTAX_PASS"

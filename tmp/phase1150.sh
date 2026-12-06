echo "========== BASH SYNTAX =========="
bash -n scripts/phase11/apply_guest_firewall.sh \
  && echo "BASH_SYNTAX_PASS"

echo "========== ROUTED POLICY ACCEPTANCE =========="
grep -n -A42 -B3 'UFW.*forward policy' \
  scripts/phase11/apply_guest_firewall.sh

echo "========== REGION A CURRENT STATE =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  ubuntu@192.168.252.2 \
  'sudo ufw status verbose'

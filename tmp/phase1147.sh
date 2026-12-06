echo "========== BASH SYNTAX =========="
bash -n scripts/phase11/apply_guest_firewall.sh \
  && echo "BASH_SYNTAX_PASS"

echo "========== ROLLOUT COMMAND PATH =========="
grep -n 'multipass exec "$INSTANCE"' \
  scripts/phase11/apply_guest_firewall.sh || true

echo "========== SSH HELPER =========="
sed -n '44,62p' scripts/phase11/apply_guest_firewall.sh

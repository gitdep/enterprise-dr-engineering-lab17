echo "========== REGION A FIREWALL =========="
multipass exec drp2-region-a -- sudo ufw status verbose

echo "========== REGION A ROLLBACK =========="
multipass exec drp2-region-a -- \
  sudo systemctl list-timers --all --no-pager | grep drp2-ufw-rollback || true

echo "========== REGION B FIREWALL =========="
multipass exec drp2-region-b-zone2 -- sudo ufw status verbose

echo "========== REGION B ROLLBACK =========="
multipass exec drp2-region-b-zone2 -- \
  sudo systemctl list-timers --all --no-pager | grep drp2-ufw-rollback || true

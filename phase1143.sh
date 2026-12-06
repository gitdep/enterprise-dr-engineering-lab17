ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.252.2 '
    echo "===== TIME ====="
    date -Is

    echo "===== UFW ====="
    sudo -n ufw status verbose

    echo "===== ROLLBACK TIMER ====="
    sudo -n systemctl status \
      drp2-ufw-rollback-region-a-1796556995.timer \
      --no-pager || true

    echo "===== ROLLBACK SERVICE ====="
    sudo -n systemctl status \
      drp2-ufw-rollback-region-a-1796556995.service \
      --no-pager || true

    echo "===== RELATED TIMERS ====="
    sudo -n systemctl list-timers --all --no-pager |
      grep drp2-ufw-rollback || true
  '

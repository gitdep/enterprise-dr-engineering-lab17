echo "========== REGION A ROUTING / FIREWALL DIAGNOSTICS =========="

ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.252.2 '
    echo "===== UFW STATUS ====="
    sudo ufw status verbose

    echo "===== UFW DEFAULT CONFIG ====="
    sudo grep -E "^(IPV6|DEFAULT_FORWARD_POLICY)=" /etc/default/ufw

    echo "===== KERNEL FORWARDING ====="
    sysctl net.ipv4.ip_forward
    sysctl net.ipv6.conf.all.forwarding
    sysctl net.ipv6.conf.default.forwarding

    echo "===== ROLLBACK TIMER ====="
    sudo systemctl status \
      drp2-ufw-rollback-region-a-1796559274.timer \
      --no-pager || true
  '

ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  ubuntu@192.168.252.2 '
    echo "===== REGION A UFW BLOCK LOG ====="
    sudo journalctl -k --since "3 minutes ago" --no-pager |
      grep -E "UFW (BLOCK|LIMIT)" |
      tail -30 || true

    echo "===== UFW LOG FILE ====="
    sudo grep -E "UFW (BLOCK|LIMIT)" /var/log/ufw.log 2>/dev/null |
      tail -20 || true
  '

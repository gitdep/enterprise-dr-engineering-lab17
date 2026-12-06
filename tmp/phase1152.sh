echo "========== TEST B -> A SSH DENY =========="

ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes ubuntu@192.168.253.2 '
    ip route get 192.168.252.2

    timeout 4 bash -c "</dev/tcp/192.168.252.2/22" \
      >/dev/null 2>&1
    rc=$?

    if [ "$rc" -eq 0 ]; then
      echo "FAIL: REGION B CAN REACH REGION A SSH"
      exit 1
    elif [ "$rc" -eq 124 ]; then
      echo "CONNECTION_TIMEOUT: likely blocked by firewall"
    else
      echo "CONNECTION_FAILED: rc=$rc; inspect route and firewall logs"
    fi
  '

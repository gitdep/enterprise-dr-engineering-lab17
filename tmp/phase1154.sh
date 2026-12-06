ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  ubuntu@192.168.253.2 '
    echo "===== B -> A TCP/22 PROBE ====="
    timeout 4 bash -c "</dev/tcp/192.168.252.2/22" \
      >/dev/null 2>&1
    echo "PROBE_RC=$?"
  '

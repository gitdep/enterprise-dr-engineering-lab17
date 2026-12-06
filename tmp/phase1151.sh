echo "========== REGION A SSH LISTENER =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes ubuntu@192.168.252.2 \
  'ip route; sudo ss -lntp | grep ":22"'

echo "========== REGION B SSH LISTENER =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes ubuntu@192.168.253.2 \
  'ip route; sudo ss -lntp | grep ":22"'

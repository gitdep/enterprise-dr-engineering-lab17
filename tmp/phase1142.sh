echo "========== REGION A SSH =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.252.2 \
  'hostname; sudo -n ufw status verbose; echo REGION_A_SSH_OK'

echo "========== REGION B SSH =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.253.2 \
  'hostname; sudo -n ufw status verbose; echo REGION_B_SSH_OK'

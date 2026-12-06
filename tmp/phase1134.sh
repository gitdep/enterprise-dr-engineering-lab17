echo "========== SSH REGION A =========="
ssh \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.252.2 \
  'hostname; id; sudo -n true && echo SUDO_OK'

echo "========== SSH REGION B =========="
ssh \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.253.2 \
  'hostname; id; sudo -n true && echo SUDO_OK'

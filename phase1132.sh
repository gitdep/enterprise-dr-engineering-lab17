echo "========== SSH REGION A =========="
ssh \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=5 \
  dr-bootstrap@192.168.252.2 \
  'hostname; id'

echo "========== SSH REGION B =========="
ssh \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=5 \
  dr-bootstrap@192.168.253.2 \
  'hostname; id'

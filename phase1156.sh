echo "========== REGION A MANAGEMENT SSH =========="

ssh -T \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o ConnectTimeout=5 \
  -o ConnectionAttempts=1 \
  -o ServerAliveInterval=2 \
  -o ServerAliveCountMax=2 \
  ubuntu@192.168.252.2 \
  'echo SSH_OK; hostname; sudo -n ufw status'

echo "REGION_A_EXIT=$?"

echo "========== REGION B MANAGEMENT SSH =========="

ssh -T \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o ConnectTimeout=5 \
  -o ConnectionAttempts=1 \
  -o ServerAliveInterval=2 \
  -o ServerAliveCountMax=2 \
  ubuntu@192.168.253.2 \
  'echo SSH_OK; hostname; sudo -n ufw status'

echo "REGION_B_EXIT=$?"

echo "========== REGION A ROLLBACK JOURNAL =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  ubuntu@192.168.252.2 '
    sudo journalctl \
      -u drp2-ufw-rollback-region-a-1796556995.timer \
      -u drp2-ufw-rollback-region-a-1796556995.service \
      --no-pager -o short-iso
  '

echo "========== REGION B ROLLBACK JOURNAL =========="
ssh -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  ubuntu@192.168.253.2 '
    sudo journalctl \
      -u drp2-ufw-rollback-region-b-1796557435.timer \
      -u drp2-ufw-rollback-region-b-1796557435.service \
      --no-pager -o short-iso
  '

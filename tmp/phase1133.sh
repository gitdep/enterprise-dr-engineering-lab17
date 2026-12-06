echo "========== REGION A SSH LOG =========="
multipass exec drp2-region-a -- \
  sudo journalctl -u ssh --since "10 minutes ago" --no-pager

echo "========== REGION B SSH LOG =========="
multipass exec drp2-region-b-zone2 -- \
  sudo journalctl -u ssh --since "10 minutes ago" --no-pager

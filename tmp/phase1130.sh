echo "========== MULTIPASS ZONES =========="
multipass zones

echo "========== ACTIVE INSTANCES =========="
multipass list

echo "========== REGION A ROUTES =========="
multipass exec drp2-region-a -- ip route

echo "========== REGION B ZONE2 ROUTES =========="
multipass exec drp2-region-b-zone2 -- ip route

echo "========== REGION B ZONE2 INTERFACES =========="
multipass exec drp2-region-b-zone2 -- ip -br address

echo "========== REGION A TO REGION B =========="
multipass exec drp2-region-a -- \
  ping -c 3 -W 2 192.168.253.1

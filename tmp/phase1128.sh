echo "========== MULTIPASS ZONES =========="
multipass zones

echo "========== MULTIPASS NETWORKS =========="
multipass networks

echo "========== REGION A NETWORK =========="
multipass exec drp2-region-a -- bash -lc '
echo "--- INTERFACES ---"
ip -br address

echo "--- ROUTES ---"
ip route

echo "--- LISTENING PORTS ---"
sudo ss -lntup

echo "--- FIREWALL ---"
sudo ufw status verbose
'

echo "========== REGION B NETWORK =========="
multipass exec drp2-region-b -- bash -lc '
echo "--- INTERFACES ---"
ip -br address

echo "--- ROUTES ---"
ip route

echo "--- LISTENING PORTS ---"
sudo ss -lntup

echo "--- FIREWALL ---"
sudo ufw status verbose
'

echo "========== REGION A TO REGION B =========="
multipass exec drp2-region-a -- bash -lc '
if command -v ping >/dev/null 2>&1; then
  ping -c 3 -W 2 192.168.252.3
else
  echo "PING_NOT_INSTALLED"
fi
'

echo "========== REGION B TO REGION A =========="
multipass exec drp2-region-b -- bash -lc '
if command -v ping >/dev/null 2>&1; then
  ping -c 3 -W 2 192.168.252.2
else
  echo "PING_NOT_INSTALLED"
fi
'

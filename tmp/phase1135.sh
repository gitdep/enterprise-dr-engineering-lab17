echo "========== REGION A UFW =========="
multipass exec drp2-region-a -- bash -lc '
sudo ufw status verbose
sudo ufw status numbered
sudo ufw show added
'

echo "========== REGION A FIREWALL CONFIG =========="
multipass exec drp2-region-a -- bash -lc '
grep -E "^[[:space:]]*IPV6=" /etc/default/ufw
sudo systemctl is-active ssh
'

echo "========== REGION B UFW =========="
multipass exec drp2-region-b-zone2 -- bash -lc '
sudo ufw status verbose
sudo ufw status numbered
sudo ufw show added
'

echo "========== REGION B FIREWALL CONFIG =========="
multipass exec drp2-region-b-zone2 -- bash -lc '
grep -E "^[[:space:]]*IPV6=" /etc/default/ufw
sudo systemctl is-active ssh
'

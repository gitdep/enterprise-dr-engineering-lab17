
echo "========== REGION A -> REGION B ZONE2 =========="
multipass exec drp2-region-a -- bash -lc '
echo "--- ROUTE DECISION ---"
ip route get 192.168.253.2

echo "--- DIRECT ICMP ---"
ping -c 5 -W 2 192.168.253.2
'

echo "========== REGION B ZONE2 -> REGION A =========="
multipass exec drp2-region-b-zone2 -- bash -lc '
echo "--- ROUTE DECISION ---"
ip route get 192.168.252.2

echo "--- DIRECT ICMP ---"
ping -c 5 -W 2 192.168.252.2
'

echo "========== GATEWAY REACHABILITY =========="
multipass exec drp2-region-a -- ping -c 3 -W 2 192.168.252.1

multipass exec drp2-region-b-zone2 -- ping -c 3 -W 2 192.168.253.1

echo "========== VM STATES =========="
multipass list

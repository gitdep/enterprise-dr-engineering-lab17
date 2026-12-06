echo "========== MULTIPASS INSTANCES =========="
multipass list

echo "========== REGION A =========="
multipass info drp2-region-a

echo "========== REGION B =========="
multipass info drp2-region-b

echo "========== REGION A IDENTITY =========="
multipass exec drp2-region-a -- \
  cat /etc/dr-production/region.env

echo "========== REGION B IDENTITY =========="
multipass exec drp2-region-b -- \
  cat /etc/dr-production/region.env

echo "========== REGION A TIME =========="
multipass exec drp2-region-a -- \
  timedatectl show -p NTPSynchronized -p NTP

echo "========== REGION B TIME =========="
multipass exec drp2-region-b -- \
  timedatectl show -p NTPSynchronized -p NTP

echo "========== HOST MEMORY =========="
memory_pressure

echo "========== HOST SWAP =========="
sysctl vm.swapusage

echo "========== DOCKER LIVE USAGE =========="
docker stats --no-stream

echo "========== DISK =========="
df -h /

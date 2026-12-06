echo "========== HOST MEMORY =========="
memory_pressure

echo "========== SWAP =========="
sysctl vm.swapusage

echo "========== DOCKER LIVE USAGE =========="
docker stats --no-stream

echo "========== REGION A =========="
multipass info drp2-region-a

echo "========== DISK =========="
df -h /

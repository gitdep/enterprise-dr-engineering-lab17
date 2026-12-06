echo "========== MULTIPASS VERSION =========="
multipass version

echo "========== MULTIPASS DRIVER =========="
multipass get local.driver

echo "========== AVAILABLE UBUNTU IMAGES =========="
multipass find

echo "========== EXISTING INSTANCES =========="
multipass list

echo "========== CURRENT MEMORY PRESSURE =========="
memory_pressure

echo "========== CURRENT SWAP USAGE =========="
sysctl vm.swapusage

echo "========== AVAILABLE DISK =========="
df -h /

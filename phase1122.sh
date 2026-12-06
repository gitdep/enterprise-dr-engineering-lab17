echo "========== MULTIPASS =========="
multipass list
multipass info drp2-region-a

echo "========== CLOUD INIT =========="
multipass exec drp2-region-a -- cloud-init status --long

echo "========== VM MEMORY =========="
multipass exec drp2-region-a -- free -h

echo "========== HOST MEMORY =========="
memory_pressure
sysctl vm.swapusage

echo "========== DISK =========="
df -h /

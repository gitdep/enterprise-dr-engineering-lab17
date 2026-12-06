echo "========== HOST OS =========="
sw_vers
uname -m

echo "========== PHYSICAL MEMORY =========="
sysctl -n hw.memsize

echo "========== AVAILABLE DISK =========="
df -h /

echo "========== MEMORY PRESSURE =========="
memory_pressure

echo "========== MULTIPASS =========="
if command -v multipass >/dev/null 2>&1; then
  multipass version
  multipass list
else
  echo "Multipass is not installed"
fi

echo "========== DOCKER MEMORY =========="
docker info --format 'Docker memory: {{.MemTotal}} bytes'

echo "========== DOCKER LIVE USAGE =========="
docker stats --no-stream \
  --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}'

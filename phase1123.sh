echo "========== CLOUD-INIT SCHEMA =========="
multipass exec drp2-region-a -- \
  sudo cloud-init schema --system

echo "========== REGION IDENTITY =========="
multipass exec drp2-region-a -- \
  sudo cat /etc/dr-production/region.env

echo "========== CHRONY SERVICE =========="
multipass exec drp2-region-a -- \
  systemctl is-active chrony

echo "========== NTP SYNCHRONIZATION =========="
multipass exec drp2-region-a -- \
  timedatectl show -p NTPSynchronized --value

echo "========== CLOUD-INIT STATUS =========="
multipass exec drp2-region-a -- \
  cloud-init status --format json

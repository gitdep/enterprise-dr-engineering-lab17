#!/usr/bin/env bash
# Create exactly one local DR Production 2.0 lab VM using Multipass.
# This is a local simulation adapter; it does not create an independent physical failure domain.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage:
  bash scripts/phase11/provision_multipass_region.sh region-a|region-b

Required local SSH public key:
  ~/.ssh/dr-production-2-multipass.pub

Optional resource overrides:
  DR_VM_MEMORY=768M
  DR_VM_CPUS=1
  DR_VM_DISK=5G
  DR_VM_TIMEOUT=900

The script creates one VM only. It never deletes, purges, restarts, or modifies
existing Docker/Kind environments.
USAGE
}

REGION="${1:-}"
case "$REGION" in
  region-a)
    INSTANCE="drp2-region-a"
    HOSTNAME="drp2-region-a-01"
    ROLE="primary"
    HOST_ID="local-vm-region-a"
    ASSET_ID="multipass-drp2-region-a"
    ;;
  region-b)
    INSTANCE="drp2-region-b"
    HOSTNAME="drp2-region-b-01"
    ROLE="warm-standby"
    HOST_ID="local-vm-region-b"
    ASSET_ID="multipass-drp2-region-b"
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

if ! command -v multipass >/dev/null 2>&1; then
  echo "ERROR: multipass is not installed or not in PATH." >&2
  exit 10
fi

if ! command -v awk >/dev/null 2>&1; then
  echo "ERROR: awk is required." >&2
  exit 10
fi

PUBKEY_FILE="${DR_SSH_PUBLIC_KEY_FILE:-$HOME/.ssh/dr-production-2-multipass.pub}"
if [ ! -f "$PUBKEY_FILE" ]; then
  echo "ERROR: SSH public key not found: $PUBKEY_FILE" >&2
  echo "Create a dedicated key pair first; never pass the private key to this script." >&2
  exit 11
fi

SSH_PUBLIC_KEY="$(cat "$PUBKEY_FILE")"
case "$SSH_PUBLIC_KEY" in
  ssh-ed25519\ *|ssh-rsa\ *|ecdsa-sha2-nistp256\ *|ecdsa-sha2-nistp384\ *|ecdsa-sha2-nistp521\ *) ;;
  *)
    echo "ERROR: public key is not a supported OpenSSH public-key line." >&2
    exit 11
    ;;
esac

DR_VM_MEMORY="${DR_VM_MEMORY:-768M}"
DR_VM_CPUS="${DR_VM_CPUS:-1}"
DR_VM_DISK="${DR_VM_DISK:-5G}"
DR_VM_TIMEOUT="${DR_VM_TIMEOUT:-900}"

if multipass info "$INSTANCE" >/dev/null 2>&1; then
  echo "ERROR: instance already exists: $INSTANCE" >&2
  echo "Refusing to replace or mutate it. Inspect with: multipass info $INSTANCE" >&2
  exit 12
fi

if [ "$DR_VM_CPUS" != "1" ]; then
  echo "WARNING: requested CPU count is $DR_VM_CPUS; 1 CPU is the laptop-safe baseline." >&2
fi

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/drp2-multipass-${REGION}.XXXXXX")"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

CLOUD_CONFIG="$TMP_DIR/cloud-init.yaml"
cat > "$CLOUD_CONFIG" <<EOF_CLOUD
#cloud-config
hostname: ${HOSTNAME}
manage_etc_hosts: true
disable_root: true
ssh_pwauth: false
ssh_authorized_keys:
  - "${SSH_PUBLIC_KEY}"
package_update: false
package_upgrade: false
packages:
  - ca-certificates
  - chrony
  - curl
  - jq
  - rsync
write_files:
  - path: /etc/dr-production/region.env
    owner: root:root
    permissions: '0644'
    content: |
      PROJECT_ID=dr-production-2
      ENVIRONMENT=nonprod
      REGION_ID=${REGION}
      REGION_ROLE=${ROLE}
      SITE_ID=local-macbook
      HOST_ID=${HOST_ID}
      ASSET_ID=${ASSET_ID}
      PARENT_FAILURE_DOMAIN_ID=macbook-air-m1
      VIRTUALIZATION_PROVIDER=multipass-qemu
      FAILURE_DOMAIN_SCOPE=local_vm_simulation
      PHYSICAL_INDEPENDENCE_VERIFIED=false
      NETWORK_ISOLATION_VERIFIED=false
      HOST_ARCHITECTURE=arm64
runcmd:
  - [systemctl, enable, --now, chrony]
  - 'timedatectl set-ntp true'
EOF_CLOUD

chmod 600 "$CLOUD_CONFIG"

echo "========== MULTIPASS PRE-PROVISION CHECK =========="
multipass version
printf 'Region: %s\nInstance: %s\nMemory: %s\nCPUs: %s\nDisk: %s\n' \
  "$REGION" "$INSTANCE" "$DR_VM_MEMORY" "$DR_VM_CPUS" "$DR_VM_DISK"
echo "Physical parent failure domain: macbook-air-m1"
echo "Cloud-init uses only the public key at: $PUBKEY_FILE"
echo "No existing instance will be replaced."

echo "========== CREATE ONE VM =========="
multipass launch 24.04 \
  --name "$INSTANCE" \
  --cpus "$DR_VM_CPUS" \
  --memory "$DR_VM_MEMORY" \
  --disk "$DR_VM_DISK" \
  --timeout "$DR_VM_TIMEOUT" \
  --cloud-init "$CLOUD_CONFIG"

echo "========== WAIT FOR CLOUD-INIT =========="
multipass exec "$INSTANCE" -- cloud-init status --wait

echo "========== CLOUD-INIT SCHEMA VALIDATION =========="
if ! multipass exec "$INSTANCE" -- sudo cloud-init schema --system; then
  echo "ERROR: cloud-init schema validation failed for $INSTANCE." >&2
  echo "The VM is intentionally retained for inspection; no automatic delete or reprovision is attempted." >&2
  exit 20
fi

echo "========== INSTANCE INFO =========="
multipass info "$INSTANCE"

echo "========== REGION IDENTITY =========="
multipass exec "$INSTANCE" -- sudo cat /etc/dr-production/region.env

echo "========== TIME SYNC =========="
multipass exec "$INSTANCE" -- timedatectl status

echo "========== PROVISIONING RESULT =========="
echo "PASS: $INSTANCE created and cloud-init completed."
echo "SCOPE: one local VM on shared MacBook physical host; not an independent physical failure domain."
echo "NEXT: inspect memory_pressure and vm.swapusage before creating the second VM."

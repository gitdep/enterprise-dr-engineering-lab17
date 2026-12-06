#!/usr/bin/env bash
# Add a Region B candidate to Multipass zone2 without replacing the existing Region B VM.
# This is a local AZ/subnet simulation on the same MacBook physical host.
set -euo pipefail

INSTANCE="drp2-region-b-zone2"
ZONE="zone2"
HOSTNAME="drp2-region-b-zone2-01"
PUBKEY_FILE="${DR_SSH_PUBLIC_KEY_FILE:-$HOME/.ssh/dr-production-2-multipass.pub}"
DR_VM_MEMORY="${DR_VM_MEMORY:-768M}"
DR_VM_CPUS="${DR_VM_CPUS:-1}"
DR_VM_DISK="${DR_VM_DISK:-5G}"
DR_VM_TIMEOUT="${DR_VM_TIMEOUT:-900}"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

command -v multipass >/dev/null 2>&1 || fail "multipass is not installed."
command -v grep >/dev/null 2>&1 || fail "grep is required."
[ -f "$PUBKEY_FILE" ] || fail "SSH public key not found: $PUBKEY_FILE"

SSH_PUBLIC_KEY="$(cat "$PUBKEY_FILE")"
case "$SSH_PUBLIC_KEY" in
  ssh-ed25519\ *|ssh-rsa\ *|ecdsa-sha2-nistp256\ *|ecdsa-sha2-nistp384\ *|ecdsa-sha2-nistp521\ *) ;;
  *) fail "Unsupported OpenSSH public-key format in $PUBKEY_FILE" ;;
esac

if multipass info "$INSTANCE" >/dev/null 2>&1; then
  fail "instance already exists: $INSTANCE; refusing to replace it."
fi

ZONES="$(multipass zones)"
printf '%s\n' "$ZONES"
printf '%s\n' "$ZONES" | grep -Eq '^zone2[[:space:]]+Available[[:space:]]+192\.168\.253\.0/24$' \
  || fail "zone2 is not available with expected subnet 192.168.253.0/24. Inspect 'multipass zones'."

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/drp2-region-b-zone2.XXXXXX")"
cleanup() { rm -rf "$TMP_DIR"; }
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
      REGION_ID=region-b
      REGION_ROLE=warm-standby
      SITE_ID=local-macbook
      HOST_ID=local-vm-region-b-zone2
      ASSET_ID=multipass-drp2-region-b-zone2
      PARENT_FAILURE_DOMAIN_ID=macbook-air-m1
      VIRTUALIZATION_PROVIDER=multipass-qemu
      MULTIPASS_ZONE=zone2
      MULTIPASS_SUBNET=192.168.253.0/24
      FAILURE_DOMAIN_SCOPE=local_multipass_az_simulation
      PHYSICAL_INDEPENDENCE_VERIFIED=false
      NETWORK_ISOLATION_VERIFIED=false
      HOST_ARCHITECTURE=arm64
runcmd:
  - [systemctl, enable, --now, chrony]
  - 'timedatectl set-ntp true'
EOF_CLOUD
chmod 600 "$CLOUD_CONFIG"

printf '========== REGION B ZONE2 PROVISIONING ==========\n'
printf 'Instance: %s\nZone: %s\nExpected subnet: %s\nMemory: %s\nCPUs: %s\nDisk: %s\n' \
  "$INSTANCE" "$ZONE" "192.168.253.0/24" "$DR_VM_MEMORY" "$DR_VM_CPUS" "$DR_VM_DISK"
printf 'Shared physical parent: macbook-air-m1\n'
printf 'SSH public key file: %s\n' "$PUBKEY_FILE"
printf 'Existing drp2-region-b is not modified by this script.\n'

multipass launch 24.04 \
  --name "$INSTANCE" \
  --zone "$ZONE" \
  --cpus "$DR_VM_CPUS" \
  --memory "$DR_VM_MEMORY" \
  --disk "$DR_VM_DISK" \
  --timeout "$DR_VM_TIMEOUT" \
  --cloud-init "$CLOUD_CONFIG"

multipass exec "$INSTANCE" -- cloud-init status --wait

INFO="$(multipass info "$INSTANCE")"
printf '%s\n' "$INFO"
printf '%s\n' "$INFO" | grep -Eq '^Zone:[[:space:]]+zone2$' || fail "instance did not land in zone2."

SCHEMA_OUTPUT="$(multipass exec "$INSTANCE" -- sudo cloud-init schema --system 2>&1)" || {
  printf '%s\n' "$SCHEMA_OUTPUT" >&2
  fail "cloud-init schema command failed."
}
printf '%s\n' "$SCHEMA_OUTPUT"
printf '%s\n' "$SCHEMA_OUTPUT" | grep -Fq 'Valid schema user-data' \
  || fail "user-data schema was not valid."

IDENTITY="$(multipass exec "$INSTANCE" -- sudo cat /etc/dr-production/region.env)"
printf '%s\n' "$IDENTITY"
printf '%s\n' "$IDENTITY" | grep -Fxq 'REGION_ID=region-b' || fail "wrong REGION_ID."
printf '%s\n' "$IDENTITY" | grep -Fxq 'MULTIPASS_ZONE=zone2' || fail "wrong MULTIPASS_ZONE metadata."

NTP="$(multipass exec "$INSTANCE" -- timedatectl show -p NTPSynchronized --value)"
[ "$NTP" = "yes" ] || fail "NTP is not synchronized (value: $NTP)."

printf 'PASS: %s created in %s with valid user-data, identity and NTP.\n' "$INSTANCE" "$ZONE"
printf 'SCOPE: local Multipass zone/subnet simulation; same MacBook physical failure domain.\n'
printf 'NEXT: test Region A <-> Region B-zone2 reachability before applying firewall policy.\n'

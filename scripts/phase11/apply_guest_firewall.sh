#!/usr/bin/env bash
# DR Production 2.0 — Phase 11.4D
# Apply a conservative UFW baseline to exactly one Multipass VM per invocation.
# Bash 3.2 compatible. Uses a transient systemd timer as an automatic rollback.
set -Eeuo pipefail

usage() {
  cat <<'USAGE'
Usage:
  bash scripts/phase11/apply_guest_firewall.sh region-a
  bash scripts/phase11/apply_guest_firewall.sh region-b

Applies to exactly one existing Multipass VM. It does not create, delete,
stop, restart, or reconfigure any VM or Docker/Kind workload.

Region mapping:
  region-a -> drp2-region-a      192.168.252.2 / management source 192.168.252.1
  region-b -> drp2-region-b-zone2 192.168.253.2 / management source 192.168.253.1
USAGE
}

fail() { echo "ERROR: $*" >&2; exit 1; }

[ "$#" -eq 1 ] || { usage; exit 2; }
REGION="$1"
case "$REGION" in
  region-a)
    INSTANCE="drp2-region-a"
    EXPECTED_IP="192.168.252.2"
    MANAGEMENT_SOURCE="192.168.252.1"
    EXPECTED_HOSTNAME="drp2-region-a-01"
    ZONE="zone1"
    ;;
  region-b)
    INSTANCE="drp2-region-b-zone2"
    EXPECTED_IP="192.168.253.2"
    MANAGEMENT_SOURCE="192.168.253.1"
    EXPECTED_HOSTNAME="drp2-region-b-zone2-01"
    ZONE="zone2"
    ;;
  *) usage; fail "region must be region-a or region-b" ;;
esac

SSH_KEY="${DRP2_SSH_KEY:-$HOME/.ssh/dr-production-2-multipass}"
[ -r "$SSH_KEY" ] || fail "SSH private key is not readable: $SSH_KEY"
command -v multipass >/dev/null 2>&1 || fail "multipass command not found"
command -v ssh >/dev/null 2>&1 || fail "ssh command not found"

SSH_OPTS=(
  -i "$SSH_KEY"
  -o IdentitiesOnly=yes
  -o PreferredAuthentications=publickey
  -o PasswordAuthentication=no
  -o BatchMode=yes
  -o ConnectTimeout=5
  -o StrictHostKeyChecking=accept-new
)

ssh_guest() {
  ssh "${SSH_OPTS[@]}" "ubuntu@${EXPECTED_IP}" "$1"
}

echo "========== PHASE 11.4D GUEST FIREWALL =========="
echo "Region:              $REGION"
echo "Instance:            $INSTANCE"
echo "Zone:                $ZONE"
echo "Guest IP:            $EXPECTED_IP"
echo "SSH management peer: $MANAGEMENT_SOURCE"
echo "SSH identity:        ubuntu"
echo "Firewall policy:     deny inbound / allow outbound / deny routed"
echo "Rollback window:     180 seconds"
echo

# Confirm instance state and avoid applying to a stale or replaced instance.
INSTANCE_INFO="$(multipass info "$INSTANCE" 2>&1)" || fail "cannot inspect Multipass instance $INSTANCE"
printf '%s\n' "$INSTANCE_INFO"
printf '%s\n' "$INSTANCE_INFO" | grep -Fq 'State:          Running' || fail "$INSTANCE is not Running"
ACTUAL_IP="$(printf '%s\n' "$INSTANCE_INFO" | awk '/IPv4:/ {print $2; exit}')"
[ "$ACTUAL_IP" = "$EXPECTED_IP" ] || fail "expected $EXPECTED_IP but Multipass reports ${ACTUAL_IP:-no IP}; stop and review mapping"

# Management SSH must work before changing any firewall setting.
echo "========== SSH PRECHECK =========="
SSH_RESULT="$(ssh_guest 'hostname; id; sudo -n true && echo SUDO_OK')" || fail "SSH precheck failed; no firewall changes made"
printf '%s\n' "$SSH_RESULT"
printf '%s\n' "$SSH_RESULT" | grep -Fxq "$EXPECTED_HOSTNAME" || fail "unexpected guest hostname; no firewall changes made"
printf '%s\n' "$SSH_RESULT" | grep -Fxq 'SUDO_OK' || fail "passwordless sudo precheck failed; no firewall changes made"

# Verify the source IP observed by sshd still matches the explicitly approved
# Multipass gateway address. This avoids silently trusting a changed NAT path.
SSH_LOG="$(ssh_guest "sudo -n journalctl -u ssh --since '3 minutes ago' --no-pager 2>&1")" || fail "cannot inspect sshd journal"
printf '%s\n' "$SSH_LOG" | grep -Fq "Accepted publickey for ubuntu from ${MANAGEMENT_SOURCE} " || {
  echo "$SSH_LOG" >&2
  fail "sshd did not confirm management source $MANAGEMENT_SOURCE; no firewall changes made"
}
echo "PASS: SSH source confirmed by sshd journal ($MANAGEMENT_SOURCE)"

# Refuse to mutate an already-active firewall.
UFW_STATUS="$(ssh_guest 'sudo -n ufw status 2>&1')" || fail "cannot inspect UFW status"
printf '%s\n' "$UFW_STATUS"
printf '%s\n' "$UFW_STATUS" | grep -Fxq 'Status: inactive' || fail "UFW is not inactive; refusing to rewrite existing firewall policy"

# Read UFW's IPv6 setting through the same SSH management path.
IPV6_SETTING="$(ssh_guest "sudo -n sh -c '. /etc/default/ufw; printf \"%s\\n\" \"\$IPV6\"'")" || fail "cannot read UFW IPv6 setting"
[ "$IPV6_SETTING" = "yes" ] || fail "UFW IPV6 must be yes for this dual-stack policy; found '${IPV6_SETTING:-unset}'"

# Unique transient timer: if SSH validation fails or this script is
# interrupted, UFW is automatically disabled after 180 seconds.
ROLLBACK_UNIT="drp2-ufw-rollback-${REGION}-$(date +%s)"
echo "========== ARM AUTOMATIC ROLLBACK =========="
ssh_guest "sudo -n systemd-run --unit='$ROLLBACK_UNIT' --on-active=180s --timer-property=AccuracySec=1s /usr/sbin/ufw --force disable"
ssh_guest "sudo -n systemctl is-active '${ROLLBACK_UNIT}.timer' >/dev/null" \
  || fail "rollback timer is not active; refusing to enable UFW"
echo "PASS: automatic UFW-disable timer armed (${ROLLBACK_UNIT}.timer)"

# Configure the allowlist before enabling the firewall.
echo "========== CONFIGURE UFW POLICY =========="
ssh_guest 'sudo -n ufw default deny incoming'
ssh_guest 'sudo -n ufw default allow outgoing'
ssh_guest 'sudo -n ufw default deny routed'
ssh_guest "sudo -n ufw allow in on eth0 proto tcp from ${MANAGEMENT_SOURCE} to any port 22"
ssh_guest 'sudo -n ufw logging low'

# Enable only after the SSH allow rule and rollback timer exist.
echo "========== ENABLE UFW =========="
ssh_guest 'sudo -n ufw --force enable'

# Inspect firewall configuration through direct SSH.
echo "========== GUEST FIREWALL STATUS =========="
ssh_guest 'sudo -n ufw status verbose'
ssh_guest 'sudo -n ufw status numbered'

# Validate from the Mac over the real SSH management path.
printf '%s\n' "========== SSH POSTCHECK =========="
POSTCHECK="$(ssh_guest 'hostname; id; sudo -n ufw status verbose')" || {
  echo "ERROR: post-enable SSH verification failed." >&2
  echo "The guest rollback timer remains armed and should disable UFW within 180 seconds." >&2
  exit 1
}
printf '%s\n' "$POSTCHECK"

printf '%s\n' "$POSTCHECK" | grep -Fq 'Status: active' \
  || fail "SSH worked but UFW does not report active; rollback timer remains armed"

printf '%s\n' "$POSTCHECK" | grep -Eq '^Default: deny \(incoming\), allow \(outgoing\), (deny|disabled) \(routed\)$' \
  || fail "unexpected UFW incoming/outgoing/routed status; rollback timer remains armed"

# The guest is not a router. Accept "disabled (routed)" only when:
# 1. UFW's configured default forward policy is DROP.
# 2. IPv4 and IPv6 kernel forwarding are disabled.
FORWARD_POLICY="$(ssh_guest "sudo -n sh -c '. /etc/default/ufw; printf \"%s\\n\" \"\$DEFAULT_FORWARD_POLICY\"'")" \
  || fail "cannot inspect UFW default forward policy"

[ "$FORWARD_POLICY" = "DROP" ] \
  || fail "UFW DEFAULT_FORWARD_POLICY must be DROP; rollback timer remains armed"

IPV4_FORWARDING="$(ssh_guest 'sudo -n sysctl -n net.ipv4.ip_forward')" \
  || fail "cannot inspect IPv4 forwarding"

IPV6_ALL_FORWARDING="$(ssh_guest 'sudo -n sysctl -n net.ipv6.conf.all.forwarding')" \
  || fail "cannot inspect IPv6 all forwarding"

IPV6_DEFAULT_FORWARDING="$(ssh_guest 'sudo -n sysctl -n net.ipv6.conf.default.forwarding')" \
  || fail "cannot inspect IPv6 default forwarding"

IPV6_ETH0_FORWARDING="$(ssh_guest 'sudo -n sysctl -n net.ipv6.conf.eth0.forwarding')" \
  || fail "cannot inspect IPv6 eth0 forwarding"

[ "$IPV4_FORWARDING" = "0" ] \
  || fail "IPv4 forwarding must be disabled; rollback timer remains armed"

[ "$IPV6_ALL_FORWARDING" = "0" ] \
  || fail "IPv6 all forwarding must be disabled; rollback timer remains armed"

[ "$IPV6_DEFAULT_FORWARDING" = "0" ] \
  || fail "IPv6 default forwarding must be disabled; rollback timer remains armed"

[ "$IPV6_ETH0_FORWARDING" = "0" ] \
  || fail "IPv6 eth0 forwarding must be disabled; rollback timer remains armed"

echo "PASS: UFW forward policy DROP; IPv4/IPv6 kernel forwarding disabled"


printf '%s\n' "$POSTCHECK" | grep -Fq "${MANAGEMENT_SOURCE}" \
  || fail "SSH allowlist rule for $MANAGEMENT_SOURCE is missing; rollback timer remains armed"

printf '%s\n' "$POSTCHECK" | grep -Fq '22/tcp' \
  || fail "SSH allowlist port 22/tcp is missing; rollback timer remains armed"

# Only cancel rollback after end-to-end SSH verification has passed.
echo "========== CANCEL AUTOMATIC ROLLBACK =========="
ssh_guest "sudo -n systemctl stop '${ROLLBACK_UNIT}.timer'"

if ssh_guest "sudo -n systemctl is-active '${ROLLBACK_UNIT}.timer' >/dev/null 2>&1"; then
  fail "rollback timer still appears active; inspect it manually"
fi

echo "PASS: $REGION guest firewall enabled and SSH management verified"
echo "PASS: IPv4/IPv6 UFW policy active; management SSH allowed only from $MANAGEMENT_SOURCE"
echo "NOTE: outbound remains allowed; app/replication ports are not opened"
echo "NOTE: run the other region separately after reviewing this region's evidence"
echo "SCOPE: guest host firewall only; this does not prove physical-region isolation"

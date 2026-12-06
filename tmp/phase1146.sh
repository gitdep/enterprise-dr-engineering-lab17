python3 - <<'PY'
from pathlib import Path

path = Path("scripts/phase11/apply_guest_firewall.sh")
content = path.read_text()

marker = 'SSH_LOG="$(multipass exec "$INSTANCE" -- sudo journalctl'

if content.count(marker) != 1:
    raise SystemExit(
        "PATCH_ABORTED: expected exactly one rollout marker. No changes made."
    )

prefix = content.split(marker, 1)[0]

tail = r'''SSH_LOG="$(ssh_guest "sudo -n journalctl -u ssh --since '3 minutes ago' --no-pager 2>&1")" || fail "cannot inspect sshd journal"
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

printf '%s\n' "$POSTCHECK" | grep -Fq 'Default: deny (incoming), allow (outgoing), deny (routed)' \
  || fail "unexpected UFW default policy; rollback timer remains armed"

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
'''

path.write_text(prefix + tail)
print("PATCH_OK: firewall rollout now uses direct SSH for guest operations")
PY

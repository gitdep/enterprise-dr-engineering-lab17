python3 - <<'PY'
from pathlib import Path

path = Path("scripts/phase11/apply_guest_firewall.sh")
content = path.read_text()

old = r'''printf '%s\n' "$POSTCHECK" | grep -Fq 'Default: deny (incoming), allow (outgoing), deny (routed)' \
  || fail "unexpected UFW default policy; rollback timer remains armed"'''

new = r'''printf '%s\n' "$POSTCHECK" | grep -Eq '^Default: deny \(incoming\), allow \(outgoing\), (deny|disabled) \(routed\)$' \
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
'''

count = content.count(old)
if count != 1:
    raise SystemExit(
        f"PATCH_ABORTED: expected one acceptance block, found {count}. "
        "No changes made."
    )

path.write_text(content.replace(old, new, 1))
print("PATCH_OK: routed-policy acceptance corrected")
PY

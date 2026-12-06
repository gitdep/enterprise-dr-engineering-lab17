echo "========== B -> A TCP/22 PROBE =========="

ssh -T \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o ConnectTimeout=5 \
  -o ServerAliveInterval=2 \
  -o ServerAliveCountMax=2 \
  ubuntu@192.168.253.2 'python3 -' <<'PY'
import socket

target = ("192.168.252.2", 22)
print(f"PROBE_STARTED: {target}", flush=True)

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.settimeout(3)
    try:
        sock.connect(target)
        print("RESULT=UNEXPECTED_CONNECTION_SUCCESS")
    except socket.timeout:
        print("RESULT=TCP_TIMEOUT")
    except OSError as exc:
        print(f"RESULT=TCP_ERROR: {exc}")
PY

echo "========== REGION A UFW BLOCK LOG =========="

ssh -T \
  -i ~/.ssh/dr-production-2-multipass \
  -o IdentitiesOnly=yes \
  -o BatchMode=yes \
  -o ConnectTimeout=5 \
  ubuntu@192.168.252.2 '
    sudo -n journalctl -k --since "3 minutes ago" --no-pager |
      grep -F "UFW BLOCK" | tail -20 || true

    sudo -n grep -F "UFW BLOCK" /var/log/ufw.log 2>/dev/null |
      tail -20 || true
  '

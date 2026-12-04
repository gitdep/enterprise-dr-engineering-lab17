cd ~/Downloads/enterprise-dr-engineering-lab17

python3 - <<'PY'
from pathlib import Path

path = Path("scripts/phase7/set-kafka-direction.sh")
text = path.read_text(encoding="utf-8")

old = r'''rendered = re.sub(
    rf"(?m)^{re.escape(active)}\.topics\s*=.*$",
    rf"{active}.topics = ^dr\\.events\\.(payments|replication-probe)$",
    rendered,
)'''

new = r'''rendered = re.sub(
    rf"(?m)^{re.escape(active)}\.topics\s*=.*$",
    lambda _match: f"{active}.topics = ^dr\\\\.events\\\\.(payments|replication-probe)$",
    rendered,
)'''

if text.count(old) != 1:
    raise SystemExit(
        "PATCH ABORTED: expected exactly one original re.sub block; no file changed."
    )

path.write_text(text.replace(old, new, 1), encoding="utf-8")
print("PASS: MM2 topic replacement now uses a callback.")
PY

cd ~/Downloads/enterprise-dr-engineering-lab17

python3 - <<'PY'
from pathlib import Path

# 1. Normalize both MM2 topic filters:
#    literal dots, exact matching, Java .properties escaping.
config_path = Path("deploy/kafka/config/mm2.properties")
lines = config_path.read_text(encoding="utf-8").splitlines()

for flow in ("A->B", "B->A"):
    matches = [
        i for i, line in enumerate(lines)
        if line.startswith(f"{flow}.topics")
    ]
    if len(matches) != 1:
        raise SystemExit(
            f"Expected exactly one {flow}.topics property; found {len(matches)}"
        )
    lines[matches[0]] = (
        flow
        + r".topics = ^dr\\.events\\.(payments|replication-probe)$"
    )

config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("PASS: normalized both MM2 topic filters")

# 2. Preserve anchors when set-kafka-direction.sh renders an active flow.
direction_path = Path("scripts/phase7/set-kafka-direction.sh")
text = direction_path.read_text(encoding="utf-8")

old = r'    rf"{active}.topics = dr\\.events\\.(payments|replication-probe)",'
new = r'    rf"{active}.topics = ^dr\\.events\\.(payments|replication-probe)$",'

if text.count(old) != 1:
    raise SystemExit(
        "Expected exactly one original topic-filter replacement in set-kafka-direction.sh"
    )

direction_path.write_text(text.replace(old, new, 1), encoding="utf-8")
print("PASS: direction switch now preserves exact topic anchors")

# 3. Require explicit confirmation before reseeding Region B.
reseed_path = Path("scripts/postgres/reseed-b.sh")
text = reseed_path.read_text(encoding="utf-8")

marker = 'source "$(dirname "$0")/lib.sh"\n'
guard = '''
if [[ "${CONFIRM_RESEED_B:-}" != "YES" ]]; then
  echo "Refusing to erase Region B PGDATA. Set CONFIRM_RESEED_B=YES after verifying Region B is fenced and Region A is primary." >&2
  exit 19
fi
'''

if "CONFIRM_RESEED_B" not in text:
    if text.count(marker) != 1:
        raise SystemExit("Could not identify reseed-b.sh insertion point")
    text = text.replace(marker, marker + guard, 1)
    reseed_path.write_text(text, encoding="utf-8")

print("PASS: reseed B requires explicit confirmation")

# 4. Pass confirmation through the Makefile target.
makefile = Path("Makefile")
text = makefile.read_text(encoding="utf-8")

old_target = "pg-reseed-b:\n\tbash scripts/postgres/reseed-b.sh\n"
new_target = (
    "pg-reseed-b:\n"
    "\tCONFIRM_RESEED_B=$(CONFIRM_RESEED_B) "
    "bash scripts/postgres/reseed-b.sh\n"
)

if old_target in text:
    text = text.replace(old_target, new_target, 1)
    makefile.write_text(text, encoding="utf-8")
elif new_target not in text:
    raise SystemExit("Could not safely identify pg-reseed-b Makefile target")

print("PASS: Makefile forwards reseed confirmation")
PY

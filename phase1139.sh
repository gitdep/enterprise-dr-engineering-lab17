python3 - <<'PY'
from pathlib import Path

path = Path("scripts/phase11/apply_guest_firewall.sh")
content = path.read_text()

old = r'gsub(/[[:space:]\"]/, "", value);'
new = r'gsub(/[[:space:]"]/, "", value);'

count = content.count(old)
if count != 1:
    raise SystemExit(
        f"Expected exactly one old AWK expression, found {count}. "
        "No changes made."
    )

path.write_text(content.replace(old, new, 1))
print("PATCH_OK: corrected AWK quote handling")
PY

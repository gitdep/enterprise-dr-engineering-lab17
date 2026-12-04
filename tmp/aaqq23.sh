python3 - <<'PY'
import re

for active in ("A->B", "B->A"):
    rendered = f"{active}.topics = placeholder\n"

    rendered = re.sub(
        rf"(?m)^{re.escape(active)}\.topics\s*=.*$",
        lambda _match: f"{active}.topics = ^dr\\\\.events\\\\.(payments|replication-probe)$",
        rendered,
    )

    line = rendered.strip()
    print(repr(line))

    assert line.count("\\") == 4, (
        f"Incorrect escaping: {line!r}"
    )
    assert line.endswith("(payments|replication-probe)$")
    assert "^dr" in line

print("PASS: both direction renderings preserve Java Properties escaping.")
PY

#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
command -v python3 >/dev/null 2>&1 || { echo 'ERROR: python3 is required.' >&2; exit 1; }
cd "$ROOT"
python3 - <<'PY'
import json
from pathlib import Path
import yaml
root = Path.cwd()
policy = json.loads((root / "config/phase7-policy.json").read_text())
assert set(policy["regions"]) == {"A", "B"}
assert policy["automation"]["auto_failover_enabled"] is False
objects = list(yaml.safe_load_all((root / "deploy/phase7/router.yaml").read_text()))
assert [(x["apiVersion"], x["kind"]) for x in objects] == [
    ("v1", "Namespace"), ("v1", "ConfigMap"), ("apps/v1", "Deployment"), ("v1", "Service")
]
assert objects[1]["data"]["default.conf"].find("region-a.svc.cluster.local") >= 0
print("Phase 7 policy JSON and Router Kubernetes manifests: PASS")
PY
python3 -m py_compile scripts/phase7/controller.py
python3 -m unittest discover -s tests -p 'test_phase7_*.py' -v

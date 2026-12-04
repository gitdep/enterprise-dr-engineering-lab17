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
integration = policy["integration"]
kafka_policy = integration["kafka"]
assert kafka_policy["group_offset_topics"] == ["dr.events.payments"]
assert set(kafka_policy["replicated_topics"]) == {
    "dr.events.payments", "dr.events.replication-probe"
}
objects = list(yaml.safe_load_all((root / "deploy/phase7/router.yaml").read_text()))
assert [(x["apiVersion"], x["kind"]) for x in objects] == [
    ("v1", "Namespace"), ("v1", "ConfigMap"), ("apps/v1", "Deployment"), ("v1", "Service")
]
assert objects[1]["data"]["default.conf"].find("region-a.svc.cluster.local") >= 0
kafka_compose = yaml.safe_load((root / "deploy/kafka/compose.yaml").read_text())
assert "kafka-tools-pg" in kafka_compose["services"]
assert "phase7-integrated" in kafka_compose["services"]["kafka-tools-pg"].get("profiles", [])
assert kafka_compose["networks"]["dr-postgres"]["external"] is True
postgres_compose = yaml.safe_load((root / "deploy/postgres/compose.yaml").read_text())
assert postgres_compose["networks"]["dr_net"]["name"] == "enterprise-dr-pg-lab-net"
assert (root / "deploy/postgres/sql/kafka-consumer-schema.sql").is_file()
assert (root / "scripts/phase7/orchestrator.py").is_file()
print("Phase 7 HTTP manifests, Phase 7.3 integration policy, Compose files and PostgreSQL sink schema: PASS")
PY
python3 -m py_compile scripts/phase7/controller.py scripts/phase7/orchestrator.py deploy/kafka/app/consumer.py deploy/kafka/app/topics.py
bash -n scripts/phase7/*.sh
python3 -m unittest discover -s tests -p 'test_phase7_*.py' -v

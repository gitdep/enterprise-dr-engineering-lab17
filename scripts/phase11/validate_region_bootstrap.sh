#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
TF_DIR="$ROOT_DIR/infra/terraform/validation/phase11-3"
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dr-phase11-3.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

fail() {
  echo "FAIL: $1" >&2
  exit 1
}

command -v terraform >/dev/null 2>&1 || fail "terraform CLI not found"
command -v python3 >/dev/null 2>&1 || fail "python3 not found"

printf '%s\n' "========== TERRAFORM FORMAT =========="
terraform fmt -check -recursive \
  "$ROOT_DIR/infra/terraform/modules/region-host-bootstrap" || fail "module terraform fmt check failed"
terraform fmt -check -recursive \
  "$TF_DIR" || fail "validation-root terraform fmt check failed"

printf '%s\n' "========== INIT (BACKEND DISABLED) =========="
terraform -chdir="$TF_DIR" init -backend=false -input=false || fail "terraform init failed"

printf '%s\n' "========== VALIDATE =========="
terraform -chdir="$TF_DIR" validate -no-color || fail "terraform validate failed"

printf '%s\n' "========== PLAN (NO PROVIDER RESOURCES EXPECTED) =========="
terraform -chdir="$TF_DIR" plan -input=false -no-color \
  -out="$TMP_DIR/region-bootstrap.tfplan" || fail "valid inventory plan failed"

terraform -chdir="$TF_DIR" show -json "$TMP_DIR/region-bootstrap.tfplan" > "$TMP_DIR/plan.json"
python3 - "$TMP_DIR/plan.json" <<'PY'
import json
import sys
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text())
changes = plan.get("resource_changes") or []
non_noop = [
    item for item in changes
    if item.get("change", {}).get("actions") != ["no-op"]
]
if non_noop:
    print("Unexpected resource changes:")
    for item in non_noop:
        print(item.get("address"), item.get("change", {}).get("actions"))
    raise SystemExit(1)

outputs = plan.get("planned_values", {}).get("outputs", {})
summary = outputs.get("provisioning_summary", {}).get("value", {})
expected = {
    "provisioning_stage": "BOOTSTRAP_ARTIFACTS_ONLY",
    "provider_resources_created": False,
    "physical_independence_verified": False,
    "kubernetes_installed": False,
    "network_isolation_verified": False,
}
for key, value in expected.items():
    if summary.get(key) != value:
        print(f"Unexpected provisioning_summary.{key}: {summary.get(key)!r}")
        raise SystemExit(1)

print("PASS: plan contains no provider infrastructure resource changes")
print("PASS: plan explicitly reports bootstrap-artifacts-only scope")
PY

printf '%s\n' "========== NEGATIVE TEST: SHARED FAILURE DOMAIN =========="
if terraform -chdir="$TF_DIR" plan -input=false -no-color \
  -var-file="profiles/invalid-shared-failure-domain.tfvars" \
  -out="$TMP_DIR/invalid.tfplan" >"$TMP_DIR/negative.log" 2>&1; then
  cat "$TMP_DIR/negative.log"
  fail "shared failure-domain inventory unexpectedly passed"
fi

python3 - "$TMP_DIR/negative.log" <<'PYNEG'
import sys
from pathlib import Path

# Terraform may wrap diagnostic detail across terminal lines. Normalize all
# whitespace before checking the intended validation messages.
log = " ".join(Path(sys.argv[1]).read_text(errors="replace").split())
required = (
    "Region A and B must have distinct host, asset, hostname, management endpoint and site identifiers.",
    "Each region needs a distinct, non-empty failure_domain_evidence_ref. This records evidence provenance; it does not independently prove physical isolation.",
)
missing = [message for message in required if message not in log]
if missing:
    print("Unexpected negative-test diagnostics; required validation message(s) not found:")
    for message in missing:
        print(f"- {message}")
    print("\nActual Terraform diagnostics:")
    print(Path(sys.argv[1]).read_text(errors="replace"))
    raise SystemExit(1)

print("PASS: expected distinct-host/site and failure-domain-evidence validations triggered")
PYNEG

echo "PASS: shared host/site/failure-domain inventory rejected"
echo "PHASE 11.3 HOST BOOTSTRAP CONTRACT VALIDATION: PASS"
echo "SCOPE: BOOTSTRAP ARTIFACTS ONLY; NO VM/NETWORK/KUBERNETES RESOURCES CREATED"

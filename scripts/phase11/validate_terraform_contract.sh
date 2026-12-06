#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MODULE_DIR="$ROOT_DIR/infra/terraform/modules/multiregion-contract"
VALIDATION_DIR="$ROOT_DIR/infra/terraform/validation/phase11-2"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

if ! command -v terraform >/dev/null 2>&1; then
  echo "ERROR: terraform CLI is required (>= 1.17.0, < 2.0.0)." >&2
  exit 127
fi

printf '%s\n' '========== TERRAFORM FORMAT =========='
terraform fmt -check -recursive "$MODULE_DIR"
terraform fmt -check -recursive "$VALIDATION_DIR"

printf '%s\n' '========== INIT (BACKEND DISABLED) =========='
terraform -chdir="$VALIDATION_DIR" init -backend=false -input=false

printf '%s\n' '========== VALIDATE =========='
terraform -chdir="$VALIDATION_DIR" validate

printf '%s\n' '========== VALID LOCAL-LITE CONTRACT PLAN =========='
terraform -chdir="$VALIDATION_DIR" plan \
  -refresh=false \
  -input=false \
  -var-file=profiles/local-lite.tfvars \
  -out="$TMP_DIR/local-lite.tfplan"

terraform show -json "$TMP_DIR/local-lite.tfplan" | python3 -c '
import json
import sys
plan = json.load(sys.stdin)
changes = [
    item for item in (plan.get("resource_changes") or [])
    if item.get("change", {}).get("actions") not in (["no-op"], [])
]
if changes:
    print("Unexpected resource changes in a contract-only plan:", file=sys.stderr)
    for item in changes:
        print(item.get("address"), item.get("change", {}).get("actions"), file=sys.stderr)
    sys.exit(1)
print("PASS: contract plan contains no infrastructure resource changes")
'

printf '%s\n' '========== NEGATIVE VALIDATION: TWO WRITERS =========='
if terraform -chdir="$VALIDATION_DIR" plan \
  -refresh=false \
  -input=false \
  -var-file=profiles/invalid-two-writers.tfvars \
  >"$TMP_DIR/invalid-plan.log" 2>&1; then
  echo "FAIL: contract accepted two write authorities." >&2
  cat "$TMP_DIR/invalid-plan.log" >&2
  exit 1
fi

if ! grep -Fq "Exactly one region must hold write authority" "$TMP_DIR/invalid-plan.log"; then
  echo "FAIL: invalid plan failed for an unexpected reason." >&2
  cat "$TMP_DIR/invalid-plan.log" >&2
  exit 1
fi

echo "PASS: contract rejected two simultaneous write authorities"
echo "PHASE 11.2 CONTRACT VALIDATION: PASS"

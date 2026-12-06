# Phase 11.2 — Terraform contract validation root

This is a disposable, no-resource Terraform root used to validate the provider-neutral topology contract. It does not import or reference the state of `local-lite`, `local-multiregion`, or any Phase 2–10 runtime.

## Validate

From the repository root after copying these additive files:

```bash
bash scripts/phase11/validate_terraform_contract.sh
```

The script runs `fmt -check`, `init -backend=false`, `validate`, a no-resource local-lite plan, and a negative test proving the contract rejects two write-authority holders. It never runs `apply`.

Terraform's default local state in this validation root is only a local test harness. `state_policy` in the input is policy metadata; it is not a backend selector. Production roots must configure their approved remote backend statically and independently.

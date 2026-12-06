# Phase 11.3 — host bootstrap contract validation

This root validates two-region host inventory and renders cloud-init artifacts without creating provider resources. It is safe to run on the MacBook as a validation-only step.

The default inventory is deliberately fictional and uses TEST-NET documentation addresses. Do not apply generated user-data to real hosts. Replace the validation public-key placeholder only in a protected target-specific root after the host/provider selection gate.

Run from the repository root:

```bash
terraform -chdir=infra/terraform/validation/phase11-3 fmt -check -recursive
terraform -chdir=infra/terraform/validation/phase11-3 init -backend=false
terraform -chdir=infra/terraform/validation/phase11-3 validate
terraform -chdir=infra/terraform/validation/phase11-3 plan
```

No apply is required. The negative profile intentionally fails Terraform validation because both regions claim the same host/site/failure-domain identity.

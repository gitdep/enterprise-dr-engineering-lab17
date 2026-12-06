# Multi-region topology contract module

This module defines and validates a provider-neutral Region A/B infrastructure contract. It deliberately creates **no resources** and declares **no cloud provider**.

## Responsibilities

- Validate the two-region baseline (`region-a` primary, `region-b` warm standby).
- Enforce exactly one baseline write-authority holder.
- Describe failure-domain boundaries separately from cloud/provider resource identifiers.
- Validate local-lite, local-multicluster, independent-host and cloud-multiregion profile invariants.
- Preserve the ownership boundary: Terraform owns infrastructure/cluster lifecycle; Argo CD owns Kubernetes application resources.
- Carry Terraform state-hardening policy metadata for later environment roots.

## Non-responsibilities

- No VPC/VNet, subnet, route, VPN, DNS, IAM, KMS, cluster, database, Kafka or traffic-manager resources.
- No automatic failover, leader election, fencing or writer promotion.
- No state backend configuration. Terraform backend blocks are configured statically in each root and cannot be selected using ordinary input variables.
- No production-readiness claim.

## Use

Call this module from a provider-specific environment root and pass a `topology` object. Provider adapters can consume its validated `normalized_topology` and `summary` outputs.

The standalone validation root at `infra/terraform/validation/phase11-2` exercises the contract using the existing `dr-local` local-lite topology without touching the existing Phase 6 roots or any deployed runtime.

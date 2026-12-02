# Production Terraform boundary and module plan

The local Phase 6 Terraform root provisions kind clusters only. It intentionally does not invent cloud account IDs, regions, CIDRs, network topology or managed-service choices.

After the target provider and landing-zone model are selected, implement and test provider-specific modules in dependency order:

1. `modules/network-region`: VPC/VNet, private/public subnets, routes, NAT/egress, security groups/NSGs, private DNS and inter-region connectivity.
2. `modules/identity`: cluster workload identity, CI deploy identity, break-glass role, least-privilege access and audit trail.
3. `modules/kubernetes-region`: EKS/AKS/GKE or approved on-prem cluster, node pools, autoscaling, encryption, private endpoint, admission policy and regional quotas.
4. `modules/registry-mirror`: regional artifact registry/repository, replication policy, image signature verification and retention.
5. `modules/traffic`: global DNS/traffic manager, health checks, weighted/priority routing, TTL and emergency cutover authority.
6. `modules/security`: KMS/HSM keys, secret manager, certificate lifecycle, egress policy and logging/audit retention.
7. `modules/observability`: metrics/logs/traces, alerting, regional dashboards, SLO and audit export.
8. `modules/stateful-data`: only after choosing PostgreSQL and Kafka operating models; integrate engine-specific replication, backup/PITR, mirror workers and fencing.

Production state requirements: encrypted remote state, object versioning, state locking, access separation, protected plan/apply pipeline, state backup and an independently rehearsed backend recovery. Do not put raw secret material in variables, outputs, plans or state. Use ephemeral/secret-manager integrations where supported and treat state as sensitive regardless.

Provider-specific code remains a deliberate decision gate. Do not deploy a generic VPC/EKS skeleton that is unconnected to the approved network, identity, security, data consistency and recovery architecture.

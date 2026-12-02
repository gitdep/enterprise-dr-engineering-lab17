# Terraform infrastructure roots

## Local-lite Kubernetes profile (Phase 6 default)

[`local-lite/`](local-lite/README.md) is the recommended local root for resource-constrained laptops. It creates one kind cluster with one control-plane node; Region A and B are represented by separate namespaces and two NodePort endpoints. Default `make p6-up` uses this root.

## Full local multi-cluster Kubernetes profile

[`local-multiregion/`](local-multiregion/README.md) creates two independent kind clusters on the same developer Docker host, with separate kubeconfigs and per-cluster NodePort mappings. It is available through `make p6-full-up` and requires more CPU/RAM. It is not physical-region isolation.

Both roots use the `tehcyx/kind` provider and are educational local labs, not cloud production infrastructure.

## Production cloud modules (provider selection required)

The production cloud implementation remains provider-neutral until the target platform and landing-zone model are selected. See [`../../docs/kubernetes-multiregion/production-terraform-boundary.md`](../../docs/kubernetes-multiregion/production-terraform-boundary.md) for the dependency-ordered module plan.

Expected cloud modules include:

- `network-region/`: VPC/VNet, private subnet, routes, egress, inter-region connectivity and private DNS.
- `identity/`: workload identity, CI identities, break-glass role and audit.
- `kubernetes-region/`: managed Kubernetes, node pools, quotas, private endpoints and policy.
- `registry-mirror/`: regional artifact replication and signature verification.
- `traffic/`: DNS/GSLB, health checks and controlled regional cutover.
- `security/`: KMS/HSM, secrets, certificates, egress and audit retention.
- `observability/`: metrics/logs/traces, SLOs and replication-lag alerts.
- `stateful-data/`: engine-specific PostgreSQL, Kafka, backup/PITR and fencing integrations.

Do not put production secrets in Terraform state. Use encrypted remote state, locking, least-privilege CI identities, protected plan/apply, state versioning/backup and independently rehearsed state-backend recovery. Provider-specific resources will be added after the cloud, accounts/projects/subscriptions, regions, CIDRs, connectivity and managed-vs-self-managed service choices are approved.

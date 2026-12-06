# Region host bootstrap module

This provider-neutral module renders first-boot cloud-init documents for two separately provisioned Ubuntu hosts. It does **not** create VMs, cloud networks, firewalls, load balancers, Kubernetes clusters or Terraform backends.

## Supported baseline

- Exactly `region-a` (primary) and `region-b` (warm standby).
- Ubuntu 22.04 or 24.04; `amd64` or `arm64`.
- Distinct host, asset, hostname, site and management endpoint identifiers.
- Distinct failure-domain evidence references, retained for audit traceability.
- Public SSH key only; private keys and passwords must never be passed to Terraform.
- `chrony`, CA certificates, `curl`, `jq` and `rsync` are installed at first boot.
- Region identity is written to `/etc/dr-production/region.env`.

## Security boundary

The generated bootstrap account is privileged (`sudo NOPASSWD`) to support initial automation. Treat it as a temporary enrollment identity: restrict SSH ingress at the provider/network layer, protect the corresponding private key, rotate or remove the account/key after the approved host-enrollment workflow, and prefer provider-native short-lived identity where available. The public key and rendered cloud-init can be stored in Terraform state; do not put private material in variables, outputs, user-data or state.

This module deliberately does not install Docker, containerd, Kubernetes, PostgreSQL, Kafka or monitoring agents. Those belong to later Phase 11 workstreams.

## Evidence limitations

Distinct IDs and evidence references are configuration assertions, not proof that two hosts are physically independent. Verify separate hypervisor/host, power, storage, network and administrative failure domains using the provider or asset-management evidence. CIDR syntax is checked here; CIDR overlap, routing, firewall and private connectivity checks are Phase 11.4.

## Consumption

A provider-specific Terraform root selected in a later implementation step can pass `host_bootstrap_artifacts.region-a.cloud_config_base64` and `region-b.cloud_config_base64` as user-data/cloud-init. Keep provider-specific VM resources outside this module.

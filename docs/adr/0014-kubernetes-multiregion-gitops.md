# ADR 0014 – Two independent Kubernetes clusters with per-region GitOps

- Status: Accepted for the local Phase 6 lab
- Date: 2026-11-29

## Context

Phases 2–5 exercised database and Kafka data-plane recovery in local Compose topologies. The next lab needs two Kubernetes control planes, infrastructure-as-code and an application deployment model that remains reconcilable when one region is unavailable.

## Decision

- Terraform with `tehcyx/kind` provisions two independent local kind clusters (`dr-region-a`, `dr-region-b`).
- Each cluster gets its own kubeconfig and host NodePort mapping; do not rely on the current kubeconfig context.
- Each cluster runs its own Argo CD instance and watches a distinct region overlay in the same remote Git repository.
- Region A is represented as the preferred active region (two demo replicas); Region B is a warm standby (one demo replica).
- Terraform owns cluster lifecycle. Argo CD owns application Kubernetes objects. No resource is managed by both.
- Traffic selection and stateful writer authority are explicit operator/data-plane responsibilities. The local readiness scripts do not silently switch DNS, PostgreSQL or Kafka.

## Consequences

- Region B's GitOps reconciler does not depend on Argo CD inside Region A.
- The Git server, container registry and credentials are dependencies shared by both reconcilers and must be independently available/mirrored in production.
- kind clusters share one Docker host and do not create real network/geographic failure domains or cross-cluster pod networking.
- The local Terraform state is intentionally not a production state backend. A cloud-specific remote state design must be implemented after provider/landing-zone selection.

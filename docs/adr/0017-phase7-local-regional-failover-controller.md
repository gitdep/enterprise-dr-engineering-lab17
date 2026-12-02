# ADR 0017 – Phase 7 local regional failover controller

- Status: Accepted for the educational Local Lite profile
- Date: 2026-12-02

## Context

Phase 6 introduced regional Kubernetes workloads, GitOps readiness checks and a manually operated traffic switch. The repository did not yet include a reproducible traffic router or a controller that made the readiness/approval decision. The next step is to rehearse guarded traffic automation without pretending that a local one-cluster simulation is production multi-region DR.

## Decision

1. Package NGINX Router resources as Kubernetes manifests under `deploy/phase7/router.yaml`.
2. Run the controller from the operator workstation, outside the demo workload namespaces. It queries the Kubernetes API through the existing local-lite kubeconfig.
3. A Region is healthy only when its Deployment, ready EndpointSlice addresses, Argo CD Application status and HTTP NodePort response all pass.
4. The destination must pass all health gates before any traffic cutover.
5. Manual cutover requires explicit `--approve`.
6. Automatic failover is disabled by default and requires both a policy switch and explicit CLI opt-in. It requires consecutive failed samples for the active Region and consecutive successful samples for the candidate.
7. Failback requires explicit operator approval and multiple consecutive recovery observations. Automatic failback is intentionally excluded to avoid flapping.
8. Router changes use ConfigMap projection plus `nginx -t` and `nginx -s reload`; the controller verifies the response and unchanged Pod UID.
9. State and JSONL audit events are local files protected by an OS file lock. They are evidence for the lab, not a distributed control plane.

## Consequences

- The lab can test observation, decision gates, approval, cutover, failback and local auditability with small resource overhead.
- The controller still depends on access to the same Kubernetes API and shares the Kind host failure domain.
- It only routes stateless demonstration HTTP traffic. It does not elect/fence database writers, validate data-plane RPO, change Kafka MM2 direction, or protect financial transactions.
- Production requires an independent management plane, provider-backed GSLB, distributed coordination, real fencing, durable audit/authorization, and data-plane recovery gates.

# ADR 0015: Phase 6 local-lite profile for resource-constrained laptops

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

The original Phase 6 local topology provisions two kind clusters, each with a control-plane and worker node, and installs an Argo CD instance in each cluster. That means four kind node containers and two Argo CD stacks on one developer workstation. This is too resource-intensive for some MacBook Air M1 configurations.

## Decision

Make the local-lite profile the default for `make p6-*`:

- one Terraform-managed kind cluster with one schedulable control-plane node;
- two logical regional namespaces (`region-a`, `region-b`);
- two region-specific Kustomize overlays and Argo CD Applications;
- one Argo CD installation;
- separate NodePort mappings for each regional demo endpoint.

Preserve the original two-cluster topology behind explicit `make p6-full-*` targets.

## Consequences

Positive:
- lower Docker/container and control-plane resource consumption;
- users can still exercise Terraform, Kustomize, GitOps reconciliation, namespace separation and regional readiness gates;
- existing full two-cluster implementation remains available for larger workstations.

Tradeoffs:
- local-lite does not prove independent Kubernetes API/control-plane failure, inter-cluster connectivity, cluster credentials isolation or physical-region resilience;
- an outage of the single kind node affects both logical regions;
- the demo endpoints are independently addressable NodePorts, not an external global traffic manager.

## Production boundary

Neither local profile is production multi-region. A real deployment requires two independent clusters in separate failure domains, global traffic/DNS, registry and Git availability planning, secrets/identity isolation, independent data planes, fencing and end-to-end RTO/RPO testing. Cloud-specific Terraform remains gated on an approved provider and landing-zone architecture.

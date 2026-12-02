# ADR 0016: Align Terraform kind provider with Kubernetes 1.37 node image

- Status: Accepted
- Date: 2026-11-29

## Context

Phase 6 v0.6.1 pinned `kindest/node:v1.37.0` but used `tehcyx/kind` provider `0.11.0`. The provider's tagged `go.mod` embeds `sigs.k8s.io/kind v0.31.0`. Kubernetes 1.36+ uses kubeadm `v1beta4`; Kubernetes 1.37 drops kubeadm `v1beta3`. Kind v0.31.0 predates v1beta4 support, while kind v0.33.0 supports it. The mismatch can cause `kubeadm init` to fail inside the kind node.

## Decision

Pin `tehcyx/kind` provider `0.13.0` in both local Terraform roots. Its tagged `go.mod` embeds `sigs.k8s.io/kind v0.33.0`, aligned with the v1.37.0 node image. Provisioning scripts run `terraform init -upgrade -input=false` to refresh an existing dependency lock file after the provider pin changes.

## Consequences

- Local-lite and full local multi-cluster profiles use a compatible kind engine for the pinned Kubernetes node image.
- The upgrade does not reduce Kubernetes memory requirements; it addresses a toolchain compatibility issue.
- Runtime success must still be confirmed on the user's Docker Desktop / Apple Silicon host. If `kubeadm init` continues failing, inspect `docker logs` and kubelet/containerd journal before attributing it to host resources.

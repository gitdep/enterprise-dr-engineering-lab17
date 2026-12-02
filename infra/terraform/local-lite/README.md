# Local-lite Kubernetes profile (Phase 6)

This is the recommended profile for a resource-constrained MacBook. Terraform creates **one** kind cluster with one control-plane node and no worker node. Two logical regions are represented by separate Kubernetes namespaces and separate Argo CD Applications in that one cluster.

| Logical region | Namespace | Argo CD Application | Host endpoint | NodePort |
|---|---|---|---:|---:|
| Region A | `region-a` | `dr-region-a` | `127.0.0.1:18080` | `30080` |
| Region B | `region-b` | `dr-region-b` | `127.0.0.1:28080` | `30081` |

There is one kubeconfig at `kubeconfig-local`, one Argo CD installation, two regional Applications and two Kustomize overlays. This profile demonstrates namespace isolation, GitOps reconciliation, regional deployment configuration, readiness gates and an operator-controlled demo traffic choice. It does **not** demonstrate independent Kubernetes control planes, cluster/API failure isolation, cross-region networking or physical-region DR.

## Toolchain compatibility

The Terraform `tehcyx/kind` provider is pinned to `0.13.0`, which embeds kind `v0.33.0`. This is intentionally aligned with the Kubernetes `v1.37.0` node image: Kubernetes `v1.36+` uses kubeadm `v1beta4`, while the older kind `v0.31.0` embedded by provider `0.11.0` predates that format.

## Prerequisites

- Docker Desktop running.
- Terraform 1.17.x, kubectl compatible with the pinned Kubernetes node image, curl and Python 3.
- `python3 -m pip install -r requirements-dev.txt` for YAML validation.
- Push the repository to an HTTPS Git remote before bootstrapping Argo CD; Argo CD cannot sync from an uncommitted local directory.

## Provision

```bash
terraform -chdir=infra/terraform/local-lite init
terraform -chdir=infra/terraform/local-lite fmt -check
terraform -chdir=infra/terraform/local-lite validate
terraform -chdir=infra/terraform/local-lite plan
terraform -chdir=infra/terraform/local-lite apply
```

The bootstrap script removes the control-plane `NoSchedule` taint so the single node can run the demo workloads. This is a local-lab optimization, not a production control-plane placement recommendation.

## GitOps

Configure `deploy/kubernetes/.env`, then run `make p6-gitops`. One Argo CD instance reconciles both `deploy/kubernetes-lite/apps/overlays/region-a` and `region-b` into their dedicated namespaces.

## Destroy

```bash
make p6-down P6_DESTROY_CONFIRM=YES
```

This deletes the one local kind cluster and both regional namespaces/workloads inside it. It does not touch Phase 2–5 Docker Compose volumes.

## Production boundary

The full two-cluster profile remains available via `make p6-full-up`, but it still runs on one Docker host. Real production needs two independent cloud/on-prem clusters, identity and network isolation, global traffic management, stateful data DR, fencing and end-to-end recovery testing. Select AWS/Azure/GCP/on-prem and the landing-zone model before implementing provider-specific Terraform.

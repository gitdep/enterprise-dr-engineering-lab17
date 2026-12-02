# Phase 6 – Kubernetes Multi-Region, Terraform and GitOps

## 1. Choose the local profile

The default `make p6-*` commands now use **local-lite**, designed for resource-constrained machines such as a MacBook Air M1. It creates one kind cluster with one control-plane node, two regional namespaces and one Argo CD installation managing two Applications.

| Profile | Kubernetes clusters | Nodes | Argo CD installs | Recommended use |
|---|---:|---:|---:|---|
| **local-lite (default)** | 1 | 1 | 1 | MacBook Air / limited RAM; learn Terraform, Kustomize, GitOps and regional readiness flows |
| full local multi-cluster | 2 | 4 (2 per cluster) | 2 | Workstation with more CPU/RAM; practice separate API/control planes and cluster kubeconfigs |

The local-lite profile does not prove independent Kubernetes control-plane failure or physical-region isolation. The full profile also runs on one Docker host; it still does not prove physical/cloud regional DR.

## 2. Local-lite architecture

```text
                         Remote Git repository
                                  |
                                  v
                         One Argo CD controller
                           /                 \
                          v                   v
                  Application A         Application B
                  overlay region-a      overlay region-b
                          |                   |
                          v                   v
                 Namespace region-a   Namespace region-b
                 Deployment (1)        Deployment (1)
                 NodePort 30080        NodePort 30081
                          |                   |
                 localhost:18080      localhost:28080
                         \                 /
                          One kind cluster
                       one control-plane node
```

Terraform owns the single kind cluster lifecycle. Argo CD owns both regional application namespaces and their Deployments, Services, ServiceAccounts and ConfigMaps. One cluster has one Kubernetes API/control plane and one node; the namespace boundaries are logical, not independent failure domains.

## 3. Toolchain pins

| Component | Pin |
|---|---|
| Terraform CLI | 1.17.x (root constraint `>= 1.17.0, < 2.0.0`) |
| `tehcyx/kind` provider | 0.13.0 (embeds kind v0.33.0) |
| kind | 0.33.0-compatible node image |
| Kubernetes node image | 1.37.0, digest pinned |
| Argo CD | 3.6.3 |
| Demo container | `busybox:1.37.0` |

These are reproducibility pins for this lab, not a recommendation to freeze production on those versions. For cloud production, use the latest patch supported by the selected managed Kubernetes service and validate add-on compatibility.

## 4. Prerequisites

- Docker Desktop running.
- Terraform 1.17.x, kubectl compatible with Kubernetes 1.37, curl and Python 3.
- `python3 -m pip install -r requirements-dev.txt` for PyYAML validation.
- Push the repository to a Git server reachable from the cluster. Argo CD cannot sync from an uncommitted local filesystem path.

## 5. Run local-lite on MacBook Air

```bash
make p6-validate
make p6-up
make p6-status
```

Terraform creates one node and maps two NodePorts:

- Region A: `http://127.0.0.1:18080/` → namespace `region-a`, NodePort `30080`.
- Region B: `http://127.0.0.1:28080/` → namespace `region-b`, NodePort `30081`.

The `lite-up.sh` script removes the single node's control-plane `NoSchedule` taint so it can host both demo workloads. This is only a local resource optimization; production control-plane nodes should not be used as application workers without a deliberate managed-cluster design.

### Configure Git source

```bash
cp deploy/kubernetes/.env.example deploy/kubernetes/.env
```

Set `P6_GIT_REPO_URL` to the pushed HTTPS repository URL and `P6_GIT_REVISION` to the branch/commit. For a private HTTPS repository, set `P6_GIT_USERNAME` and a read-only `P6_GIT_TOKEN`. Do not commit `.env`.

### Bootstrap one Argo CD for both regional Applications

```bash
make p6-gitops
```

The bootstrap installs Argo CD once, disables optional ApplicationSet/Notifications/Dex controllers when present to reduce local background load, creates a restricted `AppProject`, then creates `dr-region-a` and `dr-region-b` Applications. The two Applications reconcile different overlays into separate namespaces.

```bash
make p6-status
make p6-smoke
make p6-dr-readiness P6_DR_REGION=B
make p6-failback-readiness P6_FAILBACK_REGION=A
```

Open the Argo CD UI:

```bash
make p6-argocd-ui
```

In another terminal, retrieve the initial admin password:

```bash
kubectl --kubeconfig infra/terraform/local-lite/kubeconfig-local \
  -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo
```

UI URL: `https://127.0.0.1:8088` (port-forward session must remain running).

### Local DR / failback exercise

The readiness gate checks Argo CD `Synced/Healthy`, the regional Deployment's available replica and the matching HTTP region marker. For a local demonstration, stop the current namespace's Deployment and check the other region's readiness, then restore it. The two NodePorts remain directly addressable; this profile does not implement a global traffic manager or automatic endpoint switch.

```bash
# Simulate Region A application outage (not cluster/control-plane failure)
kubectl --kubeconfig infra/terraform/local-lite/kubeconfig-local \
  -n region-a scale deployment/region-web --replicas=0
make p6-dr-readiness P6_DR_REGION=B

# Restore Region A app before failback readiness check
kubectl --kubeconfig infra/terraform/local-lite/kubeconfig-local \
  -n region-a scale deployment/region-web --replicas=1
make p6-failback-readiness P6_FAILBACK_REGION=A
```

Because Argo CD has self-heal enabled, it may reconcile the manual replica change back to Git desired state. This is expected GitOps behavior, not a traffic switch.

### Destroy local-lite

```bash
make p6-down P6_DESTROY_CONFIRM=YES
```

This deletes the one local kind cluster and its two namespaces/workloads. It does not touch Phase 2–5 Docker Compose volumes.

## 6. Full two-cluster local profile

For a larger workstation, the original independent kind clusters and per-cluster Argo CD setup remain available:

```bash
make p6-full-up
make p6-full-gitops
make p6-full-status
make p6-full-smoke
make p6-full-dr-readiness P6_DR_REGION=B
make p6-full-failback-readiness P6_FAILBACK_REGION=A
make p6-full-down P6_DESTROY_CONFIRM=YES
```

This profile uses four kind node containers and two Argo CD installations. See [`full-two-cluster-profile.md`](full-two-cluster-profile.md) and [`infra/terraform/local-multiregion/README.md`](../../infra/terraform/local-multiregion/README.md) for details.

## 7. Production boundary

Neither local profile creates two physical/cloud regions. local-lite has one Kubernetes control plane; full profile has two control planes but still shares one Mac/Docker host and one host-level failure domain.

Production implementation remains a separate provider-specific layer requiring a selected AWS/Azure/GCP/on-prem landing zone: VPC/VNet and private routing, managed Kubernetes, cluster identity, global traffic/DNS, registry replication, secrets/KMS, observability, policy, remote encrypted Terraform state, and independent stateful data planes. PostgreSQL and Kafka authority/failback remain governed by their own Phase 2–5 runbooks. A readiness command is not a production traffic cutover and does not fence writers.

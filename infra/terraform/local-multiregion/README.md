# Local multi-region Kubernetes infrastructure (Phase 6)

This Terraform root creates two independent kind clusters on the local Docker host:

| Logical region | kind cluster | Kubernetes node image | Host HTTP port | Kubernetes NodePort |
|---|---|---|---:|---:|
| Region A | `dr-region-a` | `kindest/node:v1.37.0` (digest pinned) | `127.0.0.1:18080` | `30080` |
| Region B | `dr-region-b` | `kindest/node:v1.37.0` (digest pinned) | `127.0.0.1:28080` | `30080` |

Each cluster has one control-plane node and one worker node. The two clusters are independent Kubernetes API/control planes. They do **not** share pod networking, service discovery, storage or a quorum. This is a local multi-cluster exercise, not two physical/cloud regions.

## Prerequisites

- Docker Desktop running (allocate enough memory for four kind node containers and two Argo CD instances).
- Terraform 1.17.2 (configuration constraint: `>= 1.17.0, < 2.0.0`).
- `kubectl` compatible with Kubernetes 1.37.
- Internet access to pull the kind node image and install the pinned Argo CD manifest.

The `tehcyx/kind` Terraform provider is pinned to `0.13.0`, which embeds `sigs.k8s.io/kind v0.33.0`. This alignment is required for the Kubernetes 1.37.0 node image because kubeadm v1beta4 is required from Kubernetes 1.36 onward; the kind v0.31.0 engine embedded in provider 0.11.0 predates that support. The kind release is `v0.33.0`; its published node image is Kubernetes `v1.37.0`, pinned to the digest in `variables.tf`. The image is published for amd64 and arm64. Do not replace the tag without also validating the image digest, architecture and kind release compatibility.

## Provision

From the repository root:

```bash
terraform -chdir=infra/terraform/local-multiregion init
terraform -chdir=infra/terraform/local-multiregion fmt -check
terraform -chdir=infra/terraform/local-multiregion validate
terraform -chdir=infra/terraform/local-multiregion plan
terraform -chdir=infra/terraform/local-multiregion apply
terraform -chdir=infra/terraform/local-multiregion output clusters
```

Use the generated per-cluster kubeconfig explicitly. Do not merge the credentials into a shared kubeconfig unless you deliberately manage the resulting context names.

```bash
kubectl --kubeconfig infra/terraform/local-multiregion/kubeconfig-region-a get nodes
kubectl --kubeconfig infra/terraform/local-multiregion/kubeconfig-region-b get nodes
```

Terraform owns the **kind cluster lifecycle only**. Argo CD owns application resources. Do not manage the same Deployment, Service, ConfigMap or Namespace from both Terraform and Argo CD.

## Destroy

```bash
terraform -chdir=infra/terraform/local-multiregion destroy
```

Destroy deletes both local clusters and all workloads running inside them. It does not touch Phase 2–5 Docker Compose named volumes.

## State and credentials

This local lab uses local Terraform state for convenience. The generated state and kubeconfig files contain cluster credentials. They are ignored by Git and must remain private. Local state is **not acceptable for production**. A production environment requires an encrypted remote backend, state locking, access separation, audited CI identities, backup/versioning of state and a rehearsed state-backend recovery procedure.

Changing cluster name, node image, kind topology or mapped ports forces cluster replacement because kind clusters are immutable. Treat such changes as destructive and review the Terraform plan before applying.

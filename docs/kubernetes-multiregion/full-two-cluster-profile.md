# Phase 6 – Kubernetes Multi-Region + Terraform + GitOps

**Version:** v0.6.0 local multi-cluster implementation  
**Goal:** provision two independent Kubernetes clusters with Terraform, reconcile a region-specific workload in each cluster using Argo CD, and rehearse regional readiness/failover/failback gates without conflating application deployment with data replication.

## 1. Architecture

```text
                         Remote Git repository
                        /                     \
                       v                       v
              Argo CD in Region A      Argo CD in Region B
                       |                       |
                 Git overlay A           Git overlay B
                       |                       |
                       v                       v
             Kubernetes cluster A     Kubernetes cluster B
               dr-region-a               dr-region-b
               2 demo replicas            1 warm replica
               NodePort 30080             NodePort 30080
                       |                       |
                localhost:18080         localhost:28080
```

Terraform provisions the two local kind clusters and writes a separate kubeconfig for each. Argo CD is installed independently in both clusters. Each controller watches the same remote Git repository but a different Kustomize path:

- Region A: `deploy/kubernetes/apps/overlays/region-a` (2 replicas, preferred active region).
- Region B: `deploy/kubernetes/apps/overlays/region-b` (1 replica, warm standby).

This structure keeps the DR cluster's reconciler independent of Region A. If A is unavailable, Argo CD in B can still reconcile from Git provided the Git server and required images are reachable.

## 2. Toolchain pins

| Component | Pin | Purpose |
|---|---|---|
| Terraform CLI | 1.17.2 | Infrastructure as code |
| `tehcyx/kind` provider | 0.13.0 (embeds kind v0.33.0) | Terraform-managed local kind clusters |
| kind | 0.33.0 | Local Kubernetes clusters |
| Kubernetes node image | 1.37.0, digest pinned | Local cluster nodes; amd64/arm64 image |
| Argo CD | 3.6.3 | GitOps reconciliation |
| Demo container | `busybox:1.37.0` | Minimal HTTP responder |

The Kubernetes project currently lists 1.37 as an actively supported release branch. The kind v0.33.0 release publishes a digest-pinned 1.37.0 node image. This lab uses that published image for reproducibility; it does not imply that 1.37.0 is the latest Kubernetes patch. For cloud production, select the latest supported patch exposed by the chosen managed Kubernetes service and validate its add-on compatibility.

## 3. Phase sequence

1. **Provision:** Terraform creates `dr-region-a` and `dr-region-b`, separate control planes/workers, kubeconfig files and local NodePort mappings.
2. **Publish source:** push this repository to a Git server that both clusters can reach. Argo CD cannot sync directly from a developer's local filesystem.
3. **Bootstrap GitOps:** install the pinned Argo CD manifest in each cluster, register optional HTTPS repository credentials, create a restricted `AppProject`, and create one `Application` per region.
4. **Reconcile:** Argo CD deploys the matching overlay. A runs two replicas; B runs one warm replica. Both use the same workload contract, security context, probes and service port.
5. **Validate:** wait for Application `Synced/Healthy`, Deployment availability and the region identity HTTP response.
6. **DR readiness:** if A is unavailable, validate B's independent cluster and GitOps health before changing the real traffic manager/DNS to B.
7. **Failback readiness:** after A recovers, validate A before moving traffic back. Keep B running until the traffic change and post-cutover checks are complete.

## 4. Run it

### Prerequisites

- Docker Desktop running. The lab creates four kind node containers plus two Argo CD installations.
- Terraform 1.17.2, kubectl 1.37-compatible, curl and Python 3.
- Install the repository development dependencies once: `python3 -m pip install -r requirements-dev.txt` (includes PyYAML for manifest validation).
- A Git remote for this repository. Push the commit containing the `deploy/kubernetes/` manifests before bootstrapping Argo CD.

### Provision with Terraform

```bash
make p6-validate
make p6-full-up
make p6-full-status
```

`make p6-full-up` runs Terraform init and interactive apply. Inspect the plan before accepting it. Kubeconfigs are written under `infra/terraform/local-multiregion/` and ignored by Git.

### Configure the Git source

```bash
cp deploy/kubernetes/.env.example deploy/kubernetes/.env
```

Edit `deploy/kubernetes/.env` and set `P6_GIT_REPO_URL` to the actual pushed repository, plus `P6_GIT_REVISION` (normally `main`). For a private HTTPS repository, set `P6_GIT_USERNAME` and `P6_GIT_TOKEN`. The bootstrap script creates a namespace-scoped Argo CD repository Secret and does not print the token. Do not commit the `.env` file.

### Install Argo CD and bootstrap both Applications

```bash
make p6-full-gitops
```

The script uses the standard single-instance Argo CD manifest to reduce laptop resource use. It creates one independent Argo CD controller per cluster, with a region-scoped AppProject and self-healing/pruning enabled for the region overlay.

After sync:

```bash
make p6-full-status
make p6-full-smoke

# Optional: open the Region A Argo CD UI (Ctrl-C to stop)
make p6-full-argocd-ui P6_UI_REGION=A
```

For the initial local admin password, in another terminal run:

```bash
kubectl --kubeconfig infra/terraform/local-multiregion/kubeconfig-region-a \
  -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo
```

- Region A: `http://127.0.0.1:18080/`
- Region B: `http://127.0.0.1:28080/`

The returned HTML includes `REGION_A` or `REGION_B`, proving which regional workload served the request.

## 5. DR and failback runbook

### Region A → Region B readiness gate

```bash
make p6-full-dr-readiness P6_DR_REGION=B
```

This verifies that B's API is reachable, its Argo CD Application is Synced/Healthy, at least one `region-web` replica is available and the B NodePort responds with the expected region marker. It is a readiness check, not an automatic traffic switch.

For a real DR cutover, the incident commander must separately:

1. Confirm Region A write authority is fenced for every stateful consistency boundary.
2. Confirm database/Kafka recovery points and reconcile uncertain in-flight payments.
3. Promote or authorize the stateful data plane using its own engine-specific runbook.
4. Update DNS/GSLB/Global Accelerator/WAF routing to B after B readiness and data-integrity gates pass.
5. Validate end-to-end payment and ledger behavior, not just HTTP health.

### Region B → Region A failback readiness gate

```bash
make p6-full-failback-readiness P6_FAILBACK_REGION=A
```

Before moving production traffic back, recover and validate A, synchronize stateful data from the active B authority, fence B writers during the final cutover window, validate application release/config parity and only then update the traffic manager back to A. Keep B available until post-failback validation completes.

The demo app is stateless. These commands do not reverse Kafka replication, switch PostgreSQL authority, change DNS or fence actual application writers. Those responsibilities remain in Phases 2–5 and the future cloud traffic/fencing layer.

## 6. Terraform and GitOps ownership boundary

| Layer | Owner | What it manages |
|---|---|---|
| Local cluster lifecycle | Terraform | kind clusters, node image, node count, host port mappings, kubeconfig paths |
| Application deployment | Argo CD | Namespace, ServiceAccount, Deployment, Service, ConfigMap |
| Traffic authority | Operator / future global traffic controller | Which region receives external traffic |
| Stateful data | PostgreSQL/Kafka-specific controllers and runbooks | Database writer authority, Kafka producer/consumer ownership, offsets, replication |

Avoid managing the same Kubernetes resources from both Terraform and Argo CD. Terraform state and kubeconfig contain credentials; the local state in this lab is for practice only.

## 7. Production gaps

This Phase 6 implementation does **not** create AWS EKS, Azure AKS, GKE or on-prem Kubernetes resources. The target cloud, accounts/projects, exact regions, network CIDRs, private connectivity and managed-vs-self-managed data services have not been selected. The deployable Terraform in this phase is the local kind cluster foundation, while [`production-terraform-boundary.md`](production-terraform-boundary.md) defines the cloud adapter work that must follow that decision.

Also not implemented by local kind:

- Independent physical/cloud regions, AZ failure domains, VPC/VNet routing or private inter-region connectivity.
- Cross-cluster pod networking, service mesh, multi-cluster service discovery or global ingress/GSLB.
- Multi-broker Kafka, managed Kafka, MM2 regional workers, PostgreSQL regional clusters or storage replication.
- Registry replication, private artifact mirrors, image-signature admission policy and supply-chain attestation enforcement.
- Argo CD HA/SSO/enterprise RBAC, independent Git provider recovery, secret manager/KMS integration and remote encrypted Terraform state.
- Fencing tokens, single-writer authority, data-plane split-brain prevention and end-to-end payment reconciliation.

The local topology demonstrates two independent Kubernetes control planes and per-region GitOps reconciliation. It is not evidence of production multi-region RTO/RPO.

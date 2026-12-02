# 12 – Engineering Backlog and Next Implementation Stages

The repository starts with a deterministic local simulator. The following epics take it from a teaching simulator toward provider- and engine-specific integration labs. Each epic requires explicit design review before implementation.

## Epic 0 – Local DR lifecycle simulator (delivered in v0.1.0)

- [x] Two local Regions.
- [x] Append-only double-entry journal.
- [x] Idempotency and transaction hash chain.
- [x] Writer epoch and stale-writer rejection in simulator.
- [x] Replication and RPO gate.
- [x] Failover and failback prepare/cutover/abort.
- [x] Re-seed a divergent former Primary from the current authority during failback.
- [x] Unit tests for critical lifecycle transitions.

## Epic 1 – PostgreSQL-native DR lab (Phase 2 delivered as local integration scaffold)

- [x] Docker Compose with primary and standby PostgreSQL instances.
- [x] Native physical WAL streaming replication.
- [x] Record sender, receive, flush and replay LSN separately.
- [x] Demonstrate asynchronous lag and WAL byte-gap gate.
- [x] Demonstrate `pg_basebackup` re-seed of old Primary.
- [x] Implement lab-only stop/fence + manual promotion workflow.
- [x] Test failback B→A, reverse replication, cutover and restore A→B standby posture in an integration script.
- [ ] Execute `make pg-test` on a Docker-enabled host and retain test evidence.
- [ ] Add a sample application with production-like connection pooling and reconnect behavior.
- [x] Add a synchronous replication profile and failure behavior tests (commit-latency benchmark remains production work).
- [ ] Replace local container stop with an independent quorum/lease/fencing design for a cloud-specific implementation.

**Design boundary:** The lab pins PostgreSQL 18.7 and uses asynchronous replication by default to make WAL lag visible. A sampled zero byte-gap is not an RPO=0 guarantee. The Docker stop operation is not production STONITH or distributed fencing. Production still requires a validated sync/quorum model, independent fencing, WAL archive/PITR, TLS, secrets management, observability, capacity testing and business/financial reconciliation.

## Epic 2 – Payment provider and transaction-state simulator

- [ ] Add payment intent state machine: CREATED, SUBMITTED, UNKNOWN, SUCCEEDED, FAILED, REVERSED.
- [ ] Simulate provider response loss after successful authorization.
- [ ] Add provider status inquiry.
- [ ] Add callback signature/replay validation.
- [ ] Add idempotent retry and reconciliation report.
- [ ] Prove no duplicate debit when the response is lost during failover.

## Epic 3 – Kafka replication and event recovery (Phase 5 local lab delivered in v0.5.0)

- [x] Add independent Region A/B Kafka KRaft clusters in Docker Compose (one broker each for local practice).
- [x] Define active/passive A→B MirrorMaker 2 flow and prefixed remote topic naming.
- [x] Include a recovery consumer group and enable offset-sync/checkpoint metadata plus target offset sync.
- [x] Implement producer idempotence and a PostgreSQL idempotent consumer sink.
- [x] Disable automatic offset commit; commit DB effect before Kafka offset.
- [x] Inject crash after DB commit but before offset commit and verify redelivery is a no-op.
- [x] Add safe-by-default offset reset/replay tooling.
- [ ] Execute `make p5-test` on a Docker-enabled host and retain end-to-end evidence.
- [ ] Add actual producer/consumer watermark and replication-lag SLO dashboards.
- [ ] Add per-region multiple brokers, AZ placement, RF=3/min ISR, TLS/SASL, ACLs, quotas and independent MM2 workers.
- [ ] Add Schema Registry compatibility gates, transactional outbox/CDC, DLQ and bounded retries.

**Design boundary:** MM2 replication is asynchronous; producer `acks=all` in A does not mean Region B has received the event. Offset checkpoints can lag and produce duplicate replay. Kafka producer idempotence does not replace application-level idempotency. PostgreSQL idempotency state is part of the DR data set and must itself survive region failover.

## Epic 4 – Kubernetes and GitOps multi-region (Phase 6 local profiles delivered in v0.6.1)

- [x] Add default local-lite profile: one Terraform-managed kind node, two regional namespaces, two NodePorts and one Argo CD managing two Applications.
- [x] Preserve the full local profile: two independent kind API/control planes, separate kubeconfigs and one Argo CD per cluster.
- [x] Pin Terraform/provider, kind node image digest and Argo CD release.
- [x] Deploy Region A/B through distinct Kustomize overlays with a restricted AppProject and automated sync/self-heal/prune.
- [x] Add workload security context, regional HTTP smoke test and DR/failback readiness gates.
- [ ] Add policy/configuration parity checks and image provenance enforcement.
- [ ] Test registry outage and regional artifact mirror.
- [x] Add a local NGINX DR Router with graceful reload and response verification.
- [x] Add Phase 7 health controller using Deployment availability, EndpointSlice readiness, Argo CD state and HTTP marker checks.
- [x] Add approval-gated cutover, threshold-gated opt-in failover, controlled failback and JSONL audit evidence for the Local Lite lab.
- [ ] Integrate a real global traffic manager and production approval workflow.
- [ ] Validate application recovery without a Region A Argo CD/control-plane dependency on a true independent region.

**Design boundary:** the default local-lite profile has one Kubernetes API/control plane with two namespaces; the optional full profile has two kind clusters but still shares one Docker host. Neither is independent physical-region infrastructure. Kubeconfig and Terraform state are local secrets. GitOps requires a remote Git server. DNS/GSLB, cross-cluster pod networking, managed cloud clusters, cloud IAM/KMS and stateful data-plane failover are not provisioned here.

## Epic 5 – Infrastructure-as-Code provider implementation (cloud deployment gate)

- [ ] Select AWS/Azure/GCP/on-prem/hybrid target and landing-zone/account model.
- [ ] Separate primary, DR and cyber-recovery accounts/projects/subscriptions.
- [ ] Implement network, private connectivity, DNS, WAF and DDoS modules.
- [ ] Implement managed Kubernetes and regional node-pool/quota reservation.
- [ ] Implement managed Kafka or self-managed broker fleets, MirrorMaker workers, database, storage, backup and KMS modules.
- [ ] Add IAM/ACL, secret rotation, private DNS, observability, quotas and policy-as-code/drift detection.
- [ ] Implement encrypted remote Terraform state, state locking, backup and independently tested state-backend recovery.

## Epic 6 – Cyber recovery

- [ ] Immutable backup/vault.
- [ ] Separate identity and key recovery.
- [ ] PITR restore in isolated clean room.
- [ ] Artifact/image/model trust validation.
- [ ] Financial reconciliation after restore.
- [ ] Record chain of custody and approvals.

## Epic 7 – AI platform DR

- [ ] Regional model registry and immutable artifact mirror.
- [ ] GPU quota and capacity validation.
- [ ] Model checksum/runtime compatibility checks.
- [ ] Vector index and feature snapshot recovery.
- [ ] Durable agent workflow checkpoint.
- [ ] Tool invocation idempotency and unknown side-effect reconciliation.

## Definition of Done for every production epic

- Design and failure model reviewed.
- RTO/RPO/MBCO and capacity assumptions documented.
- Threat model and data integrity requirements approved.
- Automation is idempotent and observable.
- Negative/failure-path tests exist.
- Failover, abort and failback paths are tested.
- Evidence and owner are recorded.
- Runbooks and production-gap documentation are updated.


## Phase 3 – PostgreSQL synchronous quorum and fencing

Status: Implemented as a local Docker Compose lab; integration must be run on a Docker-enabled host/CI runner.

- [x] Three-node PostgreSQL primary + two physical standby topology.
- [x] `ANY 1` synchronous standby quorum and `synchronous_commit=on`.
- [x] Test one standby unavailable and both standbys unavailable.
- [x] Local host-level fence evidence and promotion replay watermark.
- [x] Timeline rewire, `pg_rewind`, reverse replication and failback.
- [ ] Run and retain Docker integration evidence on a Docker-enabled workstation/CI runner.
- [ ] Add a production orchestrator (e.g. Patroni + DCS) in a separately scoped epic.
- [ ] Add independent STONITH/cloud fencing and data-plane fencing-token enforcement.
- [ ] Add WAL archive/PITR and execute the fresh-base-backup fallback test when `pg_rewind` is intentionally made inapplicable.
- [ ] Add production-grade TLS, secrets management, monitoring and performance benchmarks.

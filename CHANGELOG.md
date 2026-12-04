# Changelog

## 0.8.1 - 2026-12-02

- Fixed Phase 7.3 integrated-consumer startup on macOS default Bash 3.2 by replacing Bash 4 lowercase parameter expansion with explicit, validated Region A/B service mappings.
- Excluded the Phase 5A replication telemetry topic from the payment consumer subscription; only payment-contract topics are processed into `dr_kafka`.
- Added regression tests for Bash 3.2-compatible service mapping and payment-only topic selection.
- The prior v0.8.0 runtime attempt stopped before Kafka consumption; no integrated consumer receipt or group offsets were created. This release addresses the shell startup and topic-subscription issues; workstation runtime validation is still required.

## 0.8.0 - 2026-12-02

- Added Phase 7.3 cross-layer DR orchestration across the Kubernetes HTTP Router, PostgreSQL Phase 2 primary/standby pair, and Kafka Phase 5 A/B + MirrorMaker 2.
- Added read-only cross-layer status and pre-promotion plan gates for PostgreSQL writer role, WAL lag, active transactions, Kafka broker/MM2 health, per-partition retained-topic log lengths, translated payment-consumer offsets, and target HTTP health.
- Added an optional Kafka tools runner on the PostgreSQL Compose network, an idempotent `dr_kafka` schema migration, multi-topic consumer subscriptions, and a finite Kafka-to-PostgreSQL integration receipt.
- Added guarded MM2 A→B/B→A direction switching and approval-gated HTTP commit after data-plane verification; a failed source broker no longer blocks the surviving Region from serving after its local Kafka→PostgreSQL probe succeeds.
- Added fail-closed checks for Kafka telemetry topics without consumer offsets, MM2 source loss, stale/malformed consumer receipts, target offset ranges, and source/target consumer-lag parity. MM2 direction changes avoid restarting dependent brokers.
- Added recent operator-attestation gating for the exact MM2 direction before the HTTP commit. The audit records an explicit operator acknowledgement; it does not claim to detect application freeze automatically.
- Corrected the controlled failback runbook ordering: re-seed the old PostgreSQL primary as standby before the reverse preflight, then freeze/cut over and restore the other standby.
- Added Local Lite cross-layer runbook and ADR 0018. PostgreSQL promotion and application freeze remain explicit operator actions; the workflow is not an atomic distributed transaction.
- Validation: 38 Phase 7 tests and 99 repository tests pass; Bash syntax, Python compilation, Compose YAML, policy JSON and `make p7-validate` pass. Docker runtime integration was not run in the authoring environment.
- Added local-only PostgreSQL and Kafka `.env.example` files that were absent from the prior release archive.

## [0.7.2] - Phase 7 ConfigMap projection hardening and failback target default

- Increased the bounded NGINX Router ConfigMap projection wait from 35s to 120s to accommodate asynchronous kubelet volume projection and cache propagation.
- Replaced the `grep`-only projection probe with a full mounted-file read and target parsing, so timeout errors distinguish a stale mounted config from an unreadable or malformed file and report both ConfigMap and mounted-file targets.
- Added a regression test proving that the controller retries while the mounted ConfigMap is stale and proceeds once the requested target appears.
- Added `P7_FAILBACK_TARGET ?= A` so `make p7-failback` defaults to the configured lab's default Region A instead of inheriting the cutover default Region B. Operator approval remains required.
- Updated the Phase 7 runbook examples. This release is code/unit validated; live Kind ConfigMap projection and failback still require workstation runtime verification.

## [0.7.1] - Phase 7 EndpointSlice null-safety fix

- Fixed RegionInspector handling of Kubernetes EndpointSlice responses where `items`, `endpoints`, `conditions` or `addresses` are explicitly `null`; these now normalize safely and missing backend addresses mark the Region unhealthy instead of crashing the controller.
- Added regression coverage for null EndpointSlice collections and null addresses.
- Saturated consecutive failure/success counters at their configured thresholds so watch output reports `3/3` and `2/2`, rather than misleading values such as `3/2`.
- Restored the tracked `deploy/kubernetes/.env.example` file in the release archive; the previous ZIP omitted this hidden example file.
- Validation: 19 Phase 7 tests and 76 repository unit tests pass. Full suite run with `PYTHONPATH=src`; live Kind/NGINX runtime validation remains a workstation step.

## [0.7.0] - Phase 7 Automated Regional Failover Orchestration

- Added a repository-managed NGINX DR Router manifest, Service and reproducible bootstrap command.
- Added a Python standard-library controller for regional health checks using Deployment availability, `discovery.k8s.io/v1` EndpointSlices, Argo CD health/sync state and region-specific NodePort HTTP probes.
- Added failover readiness gates, explicit operator approval, consecutive-observation thresholds, observe-only watch mode and opt-in automatic failover (disabled by default).
- Added controlled failback with repeated recovery observations and mandatory operator approval; automatic failback is not implemented.
- Router cutover updates the ConfigMap, waits for volume projection, validates and gracefully reloads NGINX, checks the actual response marker and verifies the Router Pod UID did not change.
- Added local state, process lock, JSONL audit events, unit tests, runbook and ADR 0017.
- This controls demo HTTP traffic only; it does not fence database writers, validate PostgreSQL/Kafka data recovery or provide independent physical regions. Live Kind/NGINX runtime validation remains a workstation step.

## [0.6.2] - Phase 6 kind provider / node-image compatibility fix

- Upgraded `tehcyx/kind` from 0.11.0 (embedded kind v0.31.0) to 0.13.0 (embedded kind v0.33.0) in both local Terraform roots.
- Aligned the provider's embedded kind engine with the Kubernetes 1.37.0 node image; Kubernetes 1.36+ requires kubeadm v1beta4, which kind v0.31.0 predates.
- Changed both provisioning scripts to run `terraform init -upgrade` so a previously generated lock file cannot keep the old provider selected.
- Added regression checks and documented the compatibility boundary.
- The failed local `kubeadm init` runtime has not yet been rerun on the user's Mac; provider upgrade is the targeted fix, not a claim of runtime success.

## [0.6.1] - Phase 6 local-lite profile for resource-constrained MacBooks

- Changed default `p6-*` commands to use one Terraform-managed kind cluster with one schedulable control-plane node, two regional namespaces, two NodePorts and one Argo CD installation.
- Added two namespace-scoped Kustomize overlays and separate Argo CD Applications for Region A and Region B.
- Reduced optional Argo CD background controllers in the local-lite bootstrap.
- Preserved the original two-cluster/four-node topology behind explicit `p6-full-*` targets.
- Added profile-specific Terraform, scripts, documentation and validation; production cloud resources and real independent-region DR remain out of scope until a provider/landing zone is selected.

# Changelog

## [0.6.0] - Phase 6 Kubernetes Multi-Region + Terraform + GitOps

- Added Terraform-managed local kind clusters for Region A and Region B with separate kubeconfigs and NodePort host mappings.
- Pinned Terraform 1.17.2 CLI constraint, `tehcyx/kind` provider 0.13.0 (embedded kind v0.33.0), kind node image Kubernetes 1.37.0 by digest, and Argo CD 3.6.3.
- Added one independent Argo CD controller per region, restricted AppProject bootstrap, remote Git source configuration and per-region Kustomize Applications.
- Added region-specific demo overlays: Region A uses two replicas; Region B uses one warm-standby replica. Workload includes readiness/liveness probes, resource requests/limits and restricted Pod Security settings.
- Added regional status/smoke checks and DR/failback readiness gates that intentionally do not silently change DNS or stateful writer authority.
- Added Terraform/Argo CD ownership boundaries, production-cloud Terraform module plan, runbooks, ADR 0014, static tests and CI validation.
- Cloud-specific provider resources, real independent region networking, GSLB, registry mirroring and stateful data failover remain gated on selecting the target provider and landing-zone architecture.
- Local Docker/kind/Argo CD runtime has not been executed in the authoring environment; runtime provisioning and GitOps sync must be run on the user's Docker-enabled workstation.

## [0.5.5] - Phase 5C controlled Kafka failback B→A

- Added an operator-confirmed B-side write-freeze gate before beginning failback.
- Added direction-exclusive MirrorMaker 2 configuration rendering with exact topic/group filters and the default source-prefix replication policy.
- Added B-origin event replication into A remote topics (`B.<topic>`) and verification of translated, inactive consumer-group offsets before A resumes the same group.
- Added a split consumer exercise: B commits a prefix; A resumes at the translated offset and consumes only the remaining records; PostgreSQL verifies one payment effect per event.
- Added an A-origin return-generation topic and A→B re-replication check after the controlled cutover.
- Added machine-readable per-run reports and retained source/target snapshots, consumer logs, producer logs and the original MM2 configuration under `.dr-kafka/phase5c/`.
- The runner never enables both replication directions simultaneously. On failure/interruption it restores the saved config but deliberately leaves MM2 stopped for operator inspection; on a successful exercise it restores the default A→B flow.
- Added regression tests for direction exclusivity, literal topic filters, probe metadata fingerprint stability, offset-handoff gates and failure-safe MM2 behavior (49 total tests PASS).
- Static validation and unit tests are required; Docker runtime execution must be performed on the user's Docker-enabled workstation.


## [0.5.4] - Phase 5B consumer crash-window recovery

- Added a non-destructive, run-isolated Phase 5B test using a unique one-partition topic, consumer group and idempotency key.
- Changed the crash fault injection to an abrupt `os._exit(86)` after the PostgreSQL transaction commits and before the Kafka offset commit; it deliberately skips `Consumer.close()` so Kafka must expire the crashed group member.
- Added verification that no Kafka offset is committed after the first pass, then the same offset is redelivered, PostgreSQL records a duplicate no-op, and the consumer commits offset 1.
- Added per-run PostgreSQL metrics and JSON evidence under `.dr-kafka/phase5b/`, without resetting Kafka or PostgreSQL volumes.
- Added regression tests for the crash-window invariants and documented the group-session-timeout behavior.
- Docker runtime execution must be performed on the user's Docker-enabled workstation; static validation is not a substitute for the live crash/restart exercise.

## [0.5.3] - Phase 5A baseline gate and RPO timestamp correctness

- Fixed the live-producer baseline gate: Region B may contain sequences newer than the frozen source baseline; all baseline sequences must exist and retain matching event identity, but target-ahead sequences no longer cause a false timeout.
- Kept strict exact-set reconciliation for the outage snapshot and post-recovery catch-up.
- Added `--failure-at` so `rpo_seconds_at_failure` is calculated only from an explicit simulated Region A loss timestamp.
- Renamed the always-available diagnostic to `latest_target_event_age_seconds_at_snapshot`; late manual comparisons no longer mislabel stale event age as RPO.
- Preserve baseline failure JSON and recent MM2 logs instead of discarding the wait-catchup diagnostic.
- Added regression tests for target-ahead baseline replication, event identity mismatches and explicit failure-time RPO.

## [0.5.2] - Phase 5A controlled replication lag and RPO measurement

- Added a marked continuous replication-probe stream on a dedicated topic (not the payment topic), with configurable rate and controlled stop signal.
- Added stable per-partition Kafka high-watermark snapshots and run-ID/sequence-based A/B comparison.
- Added a controlled MirrorMaker 2 outage exercise that measures unreplicated events, event timestamp lag, recovery-point age and post-restart catch-up time.
- Added Phase 5A reports under `.dr-kafka/phase5a/` without resetting existing Kafka or PostgreSQL volumes.
- Added unit tests for missing sequences, unexpected target sequences, timestamp/RPO calculation and safe run IDs.
- Docker runtime execution is intentionally performed on the user's Docker-enabled workstation; static validation does not substitute for the live MM2 outage test.

## [0.5.1] - Phase 5 least-privilege duplicate lookup fix

- Removed the unnecessary `FOR UPDATE` row lock from the append-only `processed_events` duplicate lookup. PostgreSQL requires `UPDATE` privilege for row-locking SELECT clauses; the consumer role intentionally has only `SELECT`/`INSERT`.
- Kept the idempotency registry append-only and added a regression test protecting the least-privilege SQL contract.

## [0.5.0] - Phase 5 Kafka Multi-Region and idempotent event recovery

- Added two independent Apache Kafka 4.4.0 KRaft clusters and a one-way active/passive MirrorMaker 2 A→B flow.
- Added topic replication, remote topic naming, checkpoint metadata and target consumer-group offset synchronization configuration.
- Added a Python payment-event producer with idempotent Kafka producer configuration.
- Added an at-least-once consumer that commits PostgreSQL business effects before synchronously committing Kafka offsets.
- Added unique event/idempotency constraints, payload fingerprint conflict detection and delivery-attempt audit records.
- Added deterministic crash-after-DB-commit fault injection and offset replay/reset tooling.
- Added Phase 5 runbook, ADR 0010, Compose topology and contract unit tests.
- Runtime Docker/Kafka/MirrorMaker lifecycle is not verified in the authoring environment because Docker is unavailable; run `make p5-test` on a Docker-enabled host.

## 0.3.1 – Phase 3 safety and recovery hardening

- Fixed the failback preparation fence-evidence node reference.
- Promotion now refuses to proceed if another non-fenced writable primary is detected.
- Fencing verifies the requested node is the unique detected primary before changing application access.
- Validated replication-slot identifiers before using them in SQL.
- Tightened quorum wait input validation and cleaned build-context excludes.
- Updated production-gap and implementation-backlog tracking.


## 0.1.0 – Initial lab

- Two-region SQLite ledger simulator.
- Idempotency key and SHA-256 journal chain.
- Simulated writer epochs and region outage state.
- Replication and RPO-gated failover.
- Failback write freeze, reverse replication and consistency gate.
- Failback abort before cutover.
- Unit tests and production reference documentation.


## 0.2.0 – PostgreSQL native DR lab

- Added PostgreSQL 18.7 Docker Compose primary/standby topology.
- Added native physical WAL streaming replication and physical replication slots.
- Added separate sender, receive, flush and replay LSN observability.
- Added WAL byte-gap gate and lab-only abrupt failover/promotion.
- Added base-backup re-seed of former Primary from the new writer.
- Added reverse streaming replication, controlled failback cutover, and re-seed of the DR standby.
- Added a double-entry PostgreSQL ledger with idempotency and a deferred balance constraint.
- Added integration lifecycle test and PostgreSQL-specific runbooks.
- Docker integration execution remains to be run on a host with Docker Engine and Compose; the build environment did not include Docker.
- Added a conservative volume-role startup guard that refuses ambiguous two-primary or partial-running topologies.
- Made PostgreSQL status/lag commands identify the current writer and standby in either replication direction.


## 0.3.0 – PostgreSQL synchronous quorum and fencing lab

- Added three-node PostgreSQL 18.7 primary/standby topology for `ANY 1` synchronous standby quorum.
- Added server and application-role `synchronous_commit=on` defaults and a policy verification command.
- Added automated tests for one-standby failure tolerance and write blocking when no synchronous candidate is available.
- Added local host-level fencing evidence, promotion watermark checks, and explicit separation between WAL quorum and writer authority.
- Added standby rewire after promotion, `pg_rewind` old-primary rejoin, reverse replication, controlled failback and topology restoration.
- Added Phase 3 PostgreSQL documentation, production gap analysis and ADRs.
- Docker integration could not be executed in the authoring environment because Docker/psql are unavailable; CI now runs both PostgreSQL lifecycle jobs on a Docker-enabled runner.

## Unreleased – Phase 3 HBA test fix

- Added a narrowly scoped `host all dr_app 127.0.0.1/32 scram-sha-256` rule because the Phase 3 app-role smoke test uses TCP loopback; the Docker bridge CIDR does not match loopback.
- Documented HBA reload commands for already-running nodes and clarified that `pgq-test` performs its own destructive reset, while `pgq-up` is intentionally fresh-volume-only.

## [0.3.2] - 2026-11-29

### Fixed
- Phase 3 `write-transfer.sh` and `validate-ledger.sh` now pass SQL file paths
  from the PostgreSQL container mount (`/opt/dr-lab/sql`) to `psql -f`, rather
  than passing a host filesystem path that does not exist inside the container.
- Added Phase 3 troubleshooting guidance for bind-mounted SQL files.

## Unreleased – Phase 3 no-quorum test correction

- Replaced the unsafe assumption that a `statement_timeout` during synchronous
  COMMIT proves rollback.
- The no-quorum test now observes the application backend waiting in
  `pg_stat_activity` (`SyncRep` / `WaitForStandbyConfirmation`), verifies the
  probe is not visible, reconnects one standby, and confirms the pending commit
  completes exactly once.
- Added phase progress markers around no-quorum recovery, failover and failback
  so long operations are not silent in the terminal.

## v0.3.3 – Phase 3 fence-evidence shell fix

- Fixed `qassert_local_fence_evidence` under Bash `set -u` by splitting dependent `local` assignments.
- Added a regression test for the fence-evidence guard to ensure it reports missing evidence instead of an unbound variable.
- Added a recovery note for resuming the lab after a successful local fence but failed promotion.


## v0.3.4 – pg_rewind stale postmaster.pid recovery

- Verify no running Docker container mounts the stopped target's named volume before rewind.
- Require host-side fence verification before the maintenance helper can modify the target.
- Safely remove a PGDATA-matching stale `postmaster.pid` left by the lab's SIGKILL fencing, allowing PostgreSQL 18 pg_rewind's single-user crash-recovery preflight to run.
- Add shell safety regression coverage and failback documentation.

## [0.4.0] - Phase 4 Patroni + etcd DCS + Automated Failover

- Added a separate three-member etcd v3 DCS and three-node PostgreSQL 18.7 / Patroni 4.1.5 topology.
- Added synchronous quorum mode, strict synchronous behavior, timeline and lag gates, and `pg_rewind` support in Patroni configuration.
- Added HAProxy routing based on Patroni `/primary` health checks.
- Added local lifecycle script for etcd one-member loss, automatic primary failover, former-primary replica rejoin and HAProxy write routing.
- Added Phase 4 runbook and explicit single-host / no-independent-fencing safety boundaries.
- Runtime Docker integration is not verified in the authoring environment because Docker is unavailable; run `make p4-test` on a Docker-enabled host.

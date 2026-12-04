# Enterprise DR Engineering Lab – Fintech Production Edition

A hands-on, local-first engineering lab for designing and exercising Disaster Recovery (DR), failover, reverse replication, controlled failback, and financial-data validation.

> **Important safety boundary:** This repository is an educational engineering lab and production-design reference, not a production DR orchestrator. Phase 1 uses a local JSON control plane and SQLite simulator; Phase 2 adds real PostgreSQL physical WAL streaming replication in a single-host Docker Compose lab. Neither phase implements independent distributed quorum/fencing, cloud IAM/KMS, multi-region network isolation, geographically independent production Kafka replication, payment-provider recovery, immutable cyber-vault controls, or regulatory controls. Never point these labs at production systems or use their commands to operate real money.

## What is implemented

- Two independent local Regions (`A` and `B`) with SQLite-backed append-only double-entry ledger.
- Idempotency keys and unique transaction IDs.
- Sequential transaction watermarks and SHA-256 hash chaining.
- Explicit writer epoch and a simulated single-writer control plane.
- Manual A→B replication.
- Failover gates based on transaction gap / declared RPO.
- Explicit data-loss acknowledgement for the disposable simulator.
- Stale-writer rejection after promotion.
- Failback write freeze, reverse replication (B→A), hash/balance validation, and writer cutover.
- Failback abort before cutover.
- Region-level integrity checks, cross-region comparison, snapshots, and automated tests.
- PostgreSQL 18.7 physical streaming primary/standby lab with WAL receive/flush/replay monitoring, promotion, reverse replication and failback scripts (Docker required).
- PostgreSQL three-node synchronous quorum lab (`ANY 1`), commit blocking when no synchronous candidate is available, guarded promotion, local fencing simulation, `pg_rewind`, reverse replication and controlled failback (Docker required).
- PostgreSQL Patroni + three-member etcd DCS + HAProxy role-aware routing and automated failover lab (Docker required).
- Apache Kafka 4.4.0 two-cluster KRaft lab with MirrorMaker 2 A→B replication, consumer-group offset checkpoints, replay tooling, PostgreSQL idempotent event effects, Phase 5A controlled replication-lag/RPO measurement, Phase 5B abrupt consumer crash/re-delivery verification, and Phase 5C controlled B→A failback with offset translation (Docker required).
- Phase 6 Kubernetes lab: the default MacBook-friendly profile uses one lightweight kind cluster with two regional namespaces and one Argo CD; an explicit full profile provisions two independent local kind clusters with per-region GitOps controllers.
- Phase 7 local DR controller: checks Deployment availability, EndpointSlices, Argo CD state and region-specific HTTP markers; applies approval/threshold gates; updates a repository-managed NGINX Router with graceful reload; Phase 7.3 adds human-gated PostgreSQL/Kafka readiness and Kafka→PostgreSQL probe evidence before the final HTTP cutover.

## Architecture

```mermaid
flowchart TB
  Client[Client / Test Harness] --> CLI[DR Lab CLI]
  CLI --> CP[Local Control Plane<br/>active region + epoch + phase]
  CLI --> A[Region A SQLite Ledger]
  CLI --> B[Region B SQLite Ledger]
  A -->|replicate A → B| B
  B -->|reverse replicate B → A| A
  A --> AuditA[Hash chain + double-entry validation]
  B --> AuditB[Hash chain + double-entry validation]
```

The shared local control file makes the simulator deterministic. In production, writer authority must be enforced outside the failed Region with a real quorum/lease/fencing design, and every data-plane write must reject stale fencing epochs.

## Requirements

- Python 3.11+
- No third-party runtime packages required.
- `make` is optional.

## Quick start

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .

# Run the complete local lifecycle demonstration (resets only .dr-lab-demo)
python -m dr_lab --home .dr-lab-demo demo --reset

# Or run unit tests
make test
```

Without installing the package:

```bash
PYTHONPATH=src python -m dr_lab --home .dr-lab init
PYTHONPATH=src python -m dr_lab --home .dr-lab status
```

## Manual lab walkthrough

### 1. Initialize

```bash
python -m dr_lab --home .dr-lab init
python -m dr_lab --home .dr-lab status
```

Two regions are created. Account balances are stored in minor units:

- `alice`: 1,000,000 minor units (10,000.00)
- `bob`: 0
- `merchant`: 0

### 2. Write in Region A and replicate

```bash
python -m dr_lab --home .dr-lab transfer \
  --from-account alice --to-account bob --amount 125.00 --key payment-intent-001

python -m dr_lab --home .dr-lab replicate --source A --target B
python -m dr_lab --home .dr-lab compare --left A --right B
```

### 3. Simulate a primary Region outage

```bash
python -m dr_lab --home .dr-lab region-down A
python -m dr_lab --home .dr-lab failover --target B --max-rpo-transactions 0
```

If a write exists in A but has not replicated to B, failover is blocked by the zero-gap policy. For this disposable lab only, the operator can explicitly demonstrate a data-loss acceptance path:

```bash
python -m dr_lab --home .dr-lab failover \
  --target B \
  --max-rpo-transactions 0 \
  --accept-data-loss \
  --confirm-data-loss ACCEPT-DATA-LOSS
```

This flag is deliberately explicit. It is not a recommendation for real financial systems.

### 4. Operate on DR

```bash
python -m dr_lab --home .dr-lab transfer \
  --region B --epoch 2 \
  --from-account alice --to-account merchant \
  --amount 25.00 --key dr-payment-002

python -m dr_lab --home .dr-lab validate --region B
```

### 5. Recover old Region and fail back

```bash
python -m dr_lab --home .dr-lab region-up A

# Freeze writes, replicate current Primary B -> recovered A, validate chain and balances
python -m dr_lab --home .dr-lab failback-prepare --target A

# Transfer writer authority only after the prepare gate passes
python -m dr_lab --home .dr-lab failback-cutover

python -m dr_lab --home .dr-lab validate --region A
python -m dr_lab --home .dr-lab compare --left A --right B
python -m dr_lab --home .dr-lab status
```

If failback preparation must be abandoned before cutover:

```bash
python -m dr_lab --home .dr-lab failback-abort
```

The current DR Primary resumes writes. Abort is intentionally unavailable after writer cutover; after cutover, any return to the other Region is a new controlled failover, not a casual rollback.

## CLI reference

```text
init [--reset]
status
transfer --amount AMOUNT --key KEY [--region A|B] [--epoch N]
replicate --source A|B --target A|B
region-down A|B
region-up A|B
failover --target A|B [--max-rpo-transactions N] [--accept-data-loss --confirm-data-loss ACCEPT-DATA-LOSS]
failback-prepare --target A|B
failback-cutover
failback-abort
validate --region A|B
compare [--left A|B] [--right A|B]
transactions --region A|B [--limit N]
backup --region A|B --output PATH
history
demo [--reset]
```


## Phase 2 – PostgreSQL Native DR Lab

Phase 2 adds a real PostgreSQL physical streaming-replication lab alongside the original SQLite lifecycle simulator. It uses PostgreSQL 18.7 in Docker Compose, `pg_basebackup -R`, physical replication slots, WAL sender/receive/replay monitoring, a promotion gate, B→A re-seed and controlled failback.

Quick start (requires Docker Engine and Docker Compose):

```bash
make pg-up
make pg-status
make pg-write PG_SERVICE=pg-a PG_FROM=alice PG_TO=merchant PG_AMOUNT_MINOR=12500 PG_IDEMPOTENCY_KEY=payment-intent-001
make pg-wait-catchup WAIT_SECONDS=60
make pg-lag
```

See [`docs/postgres/README.md`](docs/postgres/README.md) for the complete failover/failback walkthrough, the role-aware startup guard, replication observability in either direction, and production limitations. The PostgreSQL integration lifecycle can be exercised with `make pg-test`; it destructively resets only the named local lab volumes.

## Phase 3 – PostgreSQL synchronous quorum, fencing and `pg_rewind`

Phase 3 adds a separate three-node PostgreSQL 18.7 Compose topology: `pg-a` is the initial primary, `pg-b` and `pg-c` are physical standbys, and the primary uses `synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'` with `synchronous_commit=on`. Its test demonstrates that one standby outage can be tolerated, but application writes block/time out when both synchronous candidates are unavailable. It then exercises a local host-level fence, promotion, standby rewire, `pg_rewind`, reverse replication and controlled failback. A separate `make pgq-reseed-old-primary` command provides a destructive fresh-basebackup fallback if `pg_rewind` is not usable.

```bash
make pgq-up
make pgq-status
make pgq-verify-sync-policy
make pgq-write PGQ_NODE=pg-a PGQ_IDEMPOTENCY_KEY=phase3-payment-001
make pgq-test  # destructive: resets only the Phase 3 lab volumes
```

Read [`docs/postgres-quorum/README.md`](docs/postgres-quorum/README.md) before running the lifecycle. PostgreSQL `ANY` quorum is a WAL commit-acknowledgement mechanism, **not** leader election or production STONITH. The local Docker fence is only a lab demonstration. The Phase 3 HBA config explicitly permits the app-role TCP loopback smoke test from `127.0.0.1/32`; see the troubleshooting section if you have an older checkout.

**Execution note:** The repository-generation environment did not include Docker or `psql`, so neither PostgreSQL Compose integration lifecycle has been executed here. Run `make pg-test` and `make pgq-test` on your Docker-enabled machine. The Phase 1 simulator tests remain independent and can still be run with `make test`.

## Repository map

```text
src/dr_lab/                 Runnable Python simulator
 tests/                     Automated lifecycle and safety-gate tests
 docs/                      Program, architecture, runbooks, testing, failback
 docs/adr/                  Architecture Decision Records
 config/                    Example service catalog and recovery objectives
 infra/terraform/           Provider-neutral Terraform implementation scaffold
 deploy/kubernetes/         Example workload manifest scaffold
 scripts/                   Convenience scripts
```

## Phase 2 Docker option

```bash
docker compose build
docker compose run --rm dr-lab --home /var/lib/dr-lab init
docker compose run --rm dr-lab --home /var/lib/dr-lab status
```

The named Docker volume persists the Phase 1 simulator state. The separate PostgreSQL topology is under `deploy/postgres/compose.yaml`; see its documentation before running destructive failover/failback exercises. Both are local educational environments, not cloud DR deployments.

## Learning path

1. Read `docs/00-program-charter.md` and `docs/01-bia-rto-rpo.md`.
2. Run `demo` and inspect `control.json` plus both regional SQLite ledgers.
3. Run the lag/RPO tests in `tests/test_dr_lifecycle.py`.
4. Read the failover and failback runbooks.
5. Run the PostgreSQL Phase 2 async streaming lab in `docs/postgres/README.md`.
6. Run the PostgreSQL Phase 3 synchronous quorum/fencing lab in `docs/postgres-quorum/README.md`.
7. Run the Phase 4 Patroni + etcd DCS automatic failover lab.
8. Run the Phase 5 Kafka A→B replication, offset checkpoint, Phase 5A RPO measurement, Phase 5B consumer crash-recovery and Phase 5C controlled Kafka failback lab.
9. Run Phase 6: Terraform-provision the lightweight local cluster, bootstrap one Argo CD managing two regional namespaces; use the explicit full profile for two separate kind clusters.
10. Run Phase 7: deploy the repository-managed NGINX Router, inspect regional health, exercise approved failover/failback and optionally enable threshold-gated automatic failover in the disposable lab.
11. Run Phase 7.3: coordinate the Phase 2 PostgreSQL pair, Phase 5 Kafka/MM2 and the Phase 7 HTTP Router with data-plane gates and an integrated Kafka→PostgreSQL probe.
12. Add schema evolution, outbox/CDC, DLQ and bounded retry semantics.
13. Replace local fences with a production-grade HA authority and independently validated fencing design.
14. Implement cloud-specific Terraform for networks, Kubernetes, Kafka, PostgreSQL, security and observability after the target cloud is selected.

## Production implementation gates

Before any production adoption, design and validate at least:

- Independent quorum/lease service and enforceable fencing tokens.
- Database-engine-specific durability/replication semantics.
- Split-brain prevention and stale-primary write rejection at the data plane.
- KMS/HSM, IAM, secrets, DNS, registry, network, quota, and third-party recovery.
- Immutable backup, PITR, isolated cyber recovery, and clean-room restore.
- Kafka producer/consumer ownership, offsets, ordering, duplicate handling, and replay controls.
- Payment-provider status inquiry, idempotency, callback verification, and reconciliation.
- Financial ledger invariants and sign-off.
- Full-capacity failover or an explicitly approved minimum-business-service objective.
- Rehearsed failover **and** failback, abort paths, evidence, and executive approval.

See `docs/10-production-gap-analysis.md` for the complete boundary between this simulator and a real production platform. See `docs/12-implementation-backlog.md` for the next engineering epics, including payment-state simulation and Kafka recovery. PostgreSQL-native asynchronous physical replication is introduced in Phase 2; synchronous quorum, local fencing simulation and `pg_rewind` are introduced in Phase 3.


### Latest patch

Phase 3 v0.3.4 fixes the Bash `set -u` fence-evidence bug and safely handles the stale `postmaster.pid` left by the lab SIGKILL fence before `pg_rewind`. The wrapper verifies the old primary container is stopped and no running container mounts its volume. See `docs/postgres-quorum/03-failback-and-pg-rewind.md` for details.

## Phase 4 – Patroni + etcd DCS + Automated Failover

Phase 4 adds a separate PostgreSQL 18.7 + Patroni 4.1.5 HA topology, a three-member etcd 3.5.21 DCS, and HAProxy role-aware routing. Patroni owns leader-lock renewal, member health checks, streaming-replication orchestration, automatic failover and replica rejoin. After the three-node bootstrap, `make p4-enable-sync` applies synchronous quorum mode (`synchronous_node_count=1`) with strict synchronous behavior through the DCS; timeline/lag checks are also enabled. The etcd consensus quorum and PostgreSQL commit-acknowledgement quorum are distinct mechanisms.

```bash
make p4-up
make p4-status
make p4-enable-sync  # after all three members are healthy
make p4-write P4_CLIENT_NODE=patroni-a P4_MARKER=phase4-first-payment
make p4-validate
make p4-test  # destructive: resets only Phase 4 named lab volumes
```

HAProxy PostgreSQL endpoint: `localhost:15433`; stats: `http://localhost:18404/stats`. Read [`docs/postgres-patroni/README.md`](docs/postgres-patroni/README.md) before running. This is a single-host Docker learning lab: it does not validate independent host fencing, multi-AZ quorum or production split-brain safety.


## Phase 5 – Kafka Multi-Region, event replay, consumer offsets and idempotency

**v0.5.1 fix:** the duplicate lookup uses a plain read against the append-only idempotency registry, preserving the app role’s least-privilege `SELECT`/`INSERT` grants.

**v0.5.3 Phase 5A fixes:** the live-producer baseline gate now permits target sequences newer than the frozen baseline, while still verifying every baseline event identity. Time-based RPO is calculated only from an explicit simulated Region A loss timestamp; late manual snapshots report target-event age separately, not as RPO.

**v0.5.4 Phase 5B:** adds an abrupt consumer process exit after the PostgreSQL transaction commits but before the Kafka offset commit. The recovery test proves that Kafka redelivers the record after the crashed group member expires, PostgreSQL returns `DUPLICATE_NOOP`, and the payment effect remains exactly one.

**v0.5.5 Phase 5C:** adds a controlled Kafka B→A failback rehearsal. It freezes uncontrolled B writers by explicit operator confirmation, switches MM2 to one-way B→A, replicates a run-specific B-origin event stream and inactive consumer-group offset to A, resumes the same group on A's `B.` remote topic, validates database effects, then restores one-way A→B and proves a new A-origin return stream reaches B. MM2 is left stopped on an interrupted/failed run to avoid silently selecting a replication direction.

Phase 5 adds two independent Apache Kafka 4.4.0 KRaft clusters, with MirrorMaker 2 replicating selected topics and the recovery consumer group from Region A to Region B. The Python payment-event consumer disables automatic offset commits, commits the PostgreSQL idempotency/effect transaction first, and only then synchronously commits the Kafka offset. A crash-window exercise proves that redelivery does not apply a second DB effect.

```bash
make p5-up
make p5-status
make p5-init
make p5-write P5_COUNT=3
make p5-consume P5_MAX_MESSAGES=3 P5_IDLE_TIMEOUT_SEC=10
make p5-verify

# Phase 5A – controlled MM2 pause and measured lag/RPO (non-destructive)
make p5a-lag-test P5A_RATE_PER_SEC=5 P5A_WARMUP_SEC=8 P5A_OUTAGE_SEC=12

# Phase 5B – abrupt consumer crash after DB commit / before Kafka offset commit
make p5b-crash-recovery-test

# Phase 5C – controlled Kafka B→A failback (explicitly confirm B producer fence)
make p5c-controlled-failback-test P5C_CONFIRM_B_FENCED=YES

make p5-test  # destructive: resets only Phase 5 named volumes
```

Region A broker: `localhost:19092`; Region B broker: `localhost:29092`; local PostgreSQL sink: `localhost:15434`. Region B's mirrored topic is `A.dr.events.payments`. `make p5-init` also creates the isolated `dr.events.replication-probe` topic, mirrored to `A.dr.events.replication-probe`. Phase 5A reports are saved under `.dr-kafka/phase5a/`; Phase 5B evidence and consumer logs are saved under `.dr-kafka/phase5b/`; Phase 5C failback evidence is saved under `.dr-kafka/phase5c/`. Each Phase 5B run creates a separate topic and consumer group; it does not reset Kafka or PostgreSQL volumes. Offset reset defaults to dry-run; stop all group consumers before using `P5_EXECUTE=1`. Read [`docs/kafka/README.md`](docs/kafka/README.md) for the recovery runbook, offset semantics, producer-vs-business idempotency distinction, architecture caveats and production gaps.

**Execution note:** Docker is not installed in the repository-authoring environment. Phase 5 Compose startup, Kafka KRaft, MirrorMaker 2 data movement, crash-injection lifecycle, Phase 5A's controlled lag/RPO exercise, Phase 5B's abrupt consumer crash/re-delivery exercise and Phase 5C's reverse-replication/offset-takeover failback exercise have not been runtime-tested here. Static validation and unit tests are listed in the delivery notes. The local Phase 5 topology has one broker per region on one Docker host and is not production multi-region HA.

### Terraform / infrastructure roadmap

Yes—real infrastructure and Terraform are part of the subsequent implementation, not omitted from the program. Phase 5 validates Kafka data-plane behavior locally. Phase 6 now adds a MacBook-friendly Terraform-managed local kind cluster with two regional namespaces and one GitOps controller; an optional full profile provisions two separate local clusters. Cloud infrastructure remains provider-specific and gated on the selected landing zone. The production cloud infrastructure layer remains a separate provider-specific gate: VPC/VNet and private routing, managed Kubernetes, multi-AZ Kafka, MirrorMaker workers, IAM, KMS/secrets, DNS/traffic routing, PostgreSQL/backup resources, observability, quotas and protected remote Terraform state. We will implement concrete cloud resources after selecting AWS, Azure, GCP or on-prem/hybrid and the account/region model; provider-specific resources should not be guessed before that decision.


## Phase 6 – Kubernetes Multi-Region + Terraform + GitOps

The default Phase 6 profile is now **local-lite**, intended for resource-constrained laptops such as a MacBook Air M1. Terraform creates one kind cluster with one control-plane node; Region A and Region B are represented by separate Kubernetes namespaces (`region-a`, `region-b`) and two Argo CD Applications managed by one Argo CD installation. Regional endpoints are `localhost:18080` and `localhost:28080`.

```bash
python3 -m pip install -r requirements-dev.txt  # once, for YAML validation
make p6-validate
make p6-up                 # one lightweight kind cluster

# Push the repository to a Git server, then configure the URL/branch/token.
cp deploy/kubernetes/.env.example deploy/kubernetes/.env
# Edit deploy/kubernetes/.env before proceeding.
make p6-gitops             # one Argo CD, two regional Applications
make p6-status
make p6-smoke
make p6-dr-readiness P6_DR_REGION=B
make p6-failback-readiness P6_FAILBACK_REGION=A

# Destructive: removes the one local kind cluster and both namespaces.
make p6-down P6_DESTROY_CONFIRM=YES
```

This profile allows practice with Terraform, Kustomize, GitOps drift correction, region-specific manifests, readiness gates and a simulated application-level outage. It does **not** provide independent Kubernetes control planes or prove physical-region failure isolation. For a larger workstation, the original four-node/two-cluster topology remains available through `make p6-full-up`, `make p6-full-gitops`, `make p6-full-status`, `make p6-full-smoke` and `make p6-full-down P6_DESTROY_CONFIRM=YES`.

Read [`docs/kubernetes-multiregion/README.md`](docs/kubernetes-multiregion/README.md) before running. Both local profiles share the same Docker host failure domain. Cloud-specific Terraform remains gated on selecting AWS, Azure, GCP or on-prem/hybrid and the approved landing-zone model.

**Execution note:** local-lite Terraform apply, Docker cluster creation, Argo CD installation and live GitOps sync have not been runtime-tested in the authoring environment because Docker, Terraform and kubectl are unavailable there. Run `make p6-validate` and the workstation steps above on the Mac. Static unit/YAML/Bash validations are run before packaging.

## Phase 7 – Automated Regional Failover Orchestration

Phase 7 builds on the manually operated Phase 6 traffic switch. It adds a repository-managed NGINX Router and a local controller that evaluates Deployment availability, `discovery.k8s.io/v1` EndpointSlices, Argo CD `Synced/Healthy` state and the region-specific HTTP marker. Failover requires the destination Region to pass every readiness gate. Automatic failover is disabled by default and requires both a policy opt-in and an explicit `--auto-failover` watch invocation. Failback always requires operator approval and repeated successful recovery observations.

```bash
make p7-validate
make p7-test
make p7-bootstrap
make p7-status
make p7-plan

# Operator-approved A→B traffic cutover
make p7-cutover P7_TARGET=B P7_APPROVE=YES

# Controlled B→A traffic failback after recovery checks
make p7-failback P7_APPROVE=YES

# Observe health and thresholds without changing traffic
make p7-watch P7_AUTO_FAILOVER=NO P7_CYCLES=10
```

For an explicit automatic-failover rehearsal, first set `automation.auto_failover_enabled` to `true` in `config/phase7-policy.json`, then run `make p7-watch P7_AUTO_FAILOVER=YES`; restore the default `false` value afterward. See [`docs/phase7/README.md`](docs/phase7/README.md) for the runbook, thresholds and safety boundaries. The controller changes only the demo HTTP route: it is not a database writer-election or fencing system, its state/audit files are local, and the Local Lite regions remain two namespaces in one Kubernetes cluster.

**Execution note:** Phase 7 Python unit/static validation can be executed in the authoring environment. Live NGINX deployment, Kubernetes API interactions, ConfigMap projection, graceful reload and traffic cutover require the user's Docker/Kind cluster and must be verified there; no live cluster result is claimed by this package.


## Phase 7.3: Cross-layer DR orchestration

Phase 7.3 adds a human-gated saga across the HTTP Router, the replicated PostgreSQL Phase 2 database and Kafka Phase 5 A/B with MM2. The integrated consumer subscribes only to payment-contract topics (never the separate Phase 5A telemetry topic) and writes to PostgreSQL's `dr_kafka` schema with append-only idempotency records and a single-effect payment table. The coordinator checks DB roles/WAL, Kafka broker/MM2 direction, replicated topic and consumer-offset progress, a fresh consumer→DB receipt, and target HTTP readiness; HTTP routing is the final step.

```bash
# Existing data planes; do not reset volumes.
make pg-up
make p5-up
make p5-init
make p7x-db-init

# Baseline integrated probe and preflight.
make p7x-consume P7X_DB_REGION=A P7X_KAFKA_REGION=A
make p7x-status
make p7x-plan P7X_TARGET=B
```

Only continue to PostgreSQL promotion, MM2 direction change and `p7x-commit` after the plan reports `GO`; follow the step-by-step failover and failback runbook in [`docs/phase7/README.md`](docs/phase7/README.md). Producers and the old consumer must be frozen/stopped by the operator; the attestation is not an automated freeze mechanism. This remains a single-host local-lab saga, not production regional DR.

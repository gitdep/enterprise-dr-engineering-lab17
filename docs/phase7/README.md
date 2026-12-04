# Phase 7 – Automated Regional Failover Orchestration

## 1. Objective

Phase 6 proved that the operator can manually route HTTP traffic between Region A and Region B. Phase 7 packages that traffic layer into the repository and adds a local DR controller that observes regional health, evaluates failover gates, changes the NGINX upstream, verifies the real response and records an audit trail.

The controller manages **stateless demo HTTP traffic only**. It does not promote PostgreSQL, change Kafka replication direction, elect a writer, fence a former primary, or authorize financial writes. Those authorities remain in the Phase 2–5 data-plane labs and their runbooks.

## 2. Architecture

```text
                       Operator workstation
                    (outside the Kind workload)
                               |
                               v
                   Phase 7 DR Controller
                   - Health Inspector
                   - Policy / Gate Engine
                   - Failover State Machine
                   - Audit + State Store
                               |
                   kubectl / Kubernetes API
                               |
           +-------------------+-------------------+
           |                                       |
           v                                       v
     Namespace region-a                     Namespace region-b
     Deployment region-web                  Deployment region-web
     Service + EndpointSlice                Service + EndpointSlice
     Argo CD Application A                  Argo CD Application B
           |                                       |
           +-------------------+-------------------+
                               |
                               v
                       dr-traffic namespace
                        NGINX DR Router
                       ConfigMap + Service
                               |
                               v
                         Client traffic
```

The local-lite profile still has one Kubernetes cluster, one API server and one host. The controller runs on the operator workstation, but that workstation and the Kind cluster share the same physical host failure domain.

## 3. Health and decision gates

A Region is healthy only when all of the following checks pass:

1. `region-web` Deployment has at least `min_available_replicas` available replicas.
2. The `region-web` Service has at least one ready address in `discovery.k8s.io/v1` EndpointSlice.
3. Its Argo CD Application is `Synced` and `Healthy`.
4. Its region-specific NodePort responds with HTTP 200 and the expected `REGION_A` or `REGION_B` marker.

Failover requires the *target* Region to pass all four checks. In watch mode, automatic failover additionally requires the active Region to fail `failure_threshold` consecutive observations and the candidate to pass `candidate_success_threshold` consecutive observations.

A single failed probe does not cause a traffic switch. The controller does not automatically fail back when the original/default Region recovers; recovery and failback have different risk profiles. The watcher only switches when the currently active Region is unhealthy, so a healthy DR Region remains active after the original Region recovers. Use the manual failback command for the return to the default Region.

## 4. Files

```text
config/phase7-policy.json       Region map, health thresholds and automation switches
deploy/phase7/router.yaml       Reproducible NGINX Router resources
scripts/phase7/controller.py   Health inspection, policy gates, cutover, failback and watch
scripts/phase7/bootstrap-router.sh
scripts/phase7/validate.sh
tests/test_phase7_controller.py
.dr-phase7/state.json           Local observed Router state (generated)
.dr-phase7/events.jsonl         Append-only local audit events (generated)
```

The controller uses only the Python standard library. `kubectl` is required for all live operations. Phase 7 manifest validation uses the repository's PyYAML development dependency.

## 5. Runbook

Run from the repository root. The local-lite Phase 6 cluster and GitOps Applications must already exist and both regions must be healthy.

### 5.1 Static validation

```bash
make p7-validate
make p7-test
```

### 5.2 Deploy the Router

```bash
make p7-bootstrap
```

The manifest creates or reconciles `dr-traffic/dr-router-config`, the `dr-router` Deployment and the `dr-router` Service. Its initial upstream is Region A. The bootstrap may perform a one-time Deployment rollout when replacing the earlier hand-created Router with the repository-managed manifest.

### 5.3 Inspect health and evaluate a plan

```bash
make p7-status
make p7-plan
```

`p7-plan` is read-only. It never changes traffic. A cutover plan is `NO-GO` when the candidate Region is unhealthy. It reports a candidate when the current Region is unhealthy and the other Region is ready; manual approval or automatic observation thresholds are still required.

For a client-side smoke test, open a second terminal and run:

```bash
kubectl --kubeconfig infra/terraform/local-lite/kubeconfig-local \
  port-forward -n dr-traffic svc/dr-router 18082:80
```

Then use `curl http://127.0.0.1:18082/` from another terminal. The controller performs its own in-Pod checks, so port-forward is optional for controller operation.

### 5.4 Operator-approved failover A→B

```bash
make p7-cutover P7_TARGET=B P7_APPROVE=YES
```

The controller checks B again immediately before cutover, patches the Router ConfigMap, waits for the projected file, runs `nginx -t`, reloads NGINX in place, checks the NGINX-local `/router-status` endpoint and then verifies the proxied response through the Router. `/router-status` is served by NGINX itself, so the controller can still identify the selected Region when its application backend is down. It also verifies that the Router Pod UID did not change. If the reload or response verification fails, the controller restores the prior ConfigMap and reloads the previous route; if rollback itself fails, it reports that operator inspection is required. A Deployment restart is not part of the traffic switch.

### 5.5 Controlled failback B→A

First confirm that Region A has recovered. Then:

```bash
make p7-failback P7_APPROVE=YES
```

The controller performs `recovery_observations` consecutive successful health checks, waits `recovery_interval_seconds` between checks, and still requires the operator's explicit approval. It then changes the upstream and verifies the response. This is a traffic failback only; it does not rewind or fail back PostgreSQL/Kafka data planes.

### 5.6 Observe-only mode

```bash
make p7-watch P7_AUTO_FAILOVER=NO P7_CYCLES=10
```

The watcher prints and records health observations but does not change traffic. `P7_CYCLES=0` watches until Ctrl+C.

### 5.7 Opt-in automatic failover

Automatic failover is disabled in the committed policy. To enable it for a disposable lab exercise, edit `config/phase7-policy.json` and set:

```json
"auto_failover_enabled": true
```

Then start:

```bash
make p7-watch P7_AUTO_FAILOVER=YES
```

Both policy opt-in and the command-line flag are required. The controller switches only after the configured consecutive-failure and candidate-success thresholds pass. It does not automatically fail back. Restore `auto_failover_enabled` to `false` after the exercise.

### 5.8 State and evidence

The controller writes local state and JSON Lines audit events under `.dr-phase7/`. Events include health observations, blocked transitions, successful cutovers and no-op requests. These files are local evidence, not a replicated/quorum-backed control plane. Preserve the directory with the lab evidence when recording an exercise; do not commit it to Git.

## 6. Important safety boundaries

- The controller changes only NGINX HTTP routing for the demo `region-web` application.
- It does not prove data replication is caught up and does not evaluate PostgreSQL WAL, Kafka offsets, transaction loss, RPO or payment reconciliation.
- It does not grant or revoke database writer authority and is not a split-brain prevention mechanism.
- The local state file and `fcntl` lock are single-host coordination only, not distributed consensus or a lease service.
- It depends on access to the same Kubernetes API. If the entire cluster/control plane is unavailable, this Local Lite controller cannot perform cutover.
- Region A and B are namespaces in one cluster. This is application-level regional simulation, not independent cloud-region DR.
- Never point the controller or its commands at production systems.

Production requires a provider-backed global traffic manager, an independent management/control plane, real regional health signals, explicit approval workflow, durable audit, identity and authorization, rate-limited/idempotent actions, independent fencing and data-plane write authority, data recovery gates, and end-to-end RTO/RPO/capacity rehearsals.

## 7.3 Cross-layer orchestration: HTTP + PostgreSQL + Kafka

Phase 7.3 adds a human-gated coordinator across the existing Phase 2 PostgreSQL pair, Phase 5 Kafka A/B + MirrorMaker 2, and the Phase 7 NGINX Router. The coordinator deliberately does **not** pretend that the three local labs were already one data plane:

```mermaid
flowchart LR
  OP[Operator / approval] --> ORCH[Phase 7.3 orchestrator]
  ORCH -->|readiness gates| PG[(PostgreSQL A/B)]
  ORCH -->|broker, MM2, offset gates| K[Kafka A/B + MM2]
  K -->|local + mirrored payment topics| C[Integrated consumer]
  C -->|idempotent DB transaction| PG
  ORCH -->|last step: approved route switch| R[NGINX HTTP Router]
```

- The Kafka tools service gets an optional `kafka-tools-pg` runner attached to the PostgreSQL Compose network. It is only selected by Phase 7 commands; the standalone Phase 5 `kafka-tools`/`ledger-db` path remains unchanged.
- `dr_kafka` consumer tables are installed on the current PostgreSQL primary and must appear on its physical standby through WAL replay.
- A dedicated consumer group, `dr-p7x-integrated-ledger`, is replicated by MM2. The consumer can subscribe to both the source-origin remote topic and the new active Region's local topic during takeover.
- `p7x-plan` checks PostgreSQL role/WAL/transaction state, both Kafka brokers and MM2 before failover, per-partition retained-topic log lengths, translated payment-consumer offsets, and target HTTP health. It intentionally does not require a consumer-group offset for the telemetry-only replication-probe topic.
- PostgreSQL promotion and application write/consumer fencing remain explicit operator actions. `p7x-commit` verifies the resulting DB writer, target Kafka broker, reverse MM2 direction, a fresh Kafka-to-PostgreSQL consumer receipt, and target HTTP health before it changes the Router. If the old source Kafka broker is actually unavailable, the surviving target can serve after its local Kafka→PostgreSQL probe passes; MM2 can be restored when the source returns. HTTP is always last.

### 7.3.1 Start the existing lab data planes

Do not reset volumes. Bring up the Phase 2 database pair first so its Docker network exists, then Phase 5 Kafka:

```bash
make pg-up
make p5-up
make p5-init
```

Install the Kafka consumer schema on whichever PostgreSQL node is the current primary. The command waits for the schema to become visible on the standby:

```bash
make p7x-db-init
```

Run the integrated consumer once in the baseline active Region A. It emits a unique one-record payment probe to `dr.events.payments`, consumes only payment-contract topics (the local topic and any available `A.`/`B.`-prefixed mirrored payment topic) with a dedicated group, and verifies exactly one idempotent database effect in PostgreSQL A. The Phase 5A `dr.events.replication-probe` topic is telemetry-only and is deliberately excluded from this payment sink. Missing remote payment topics are excluded until MM2 has created them:

```bash
make p7x-consume P7X_DB_REGION=A P7X_KAFKA_REGION=A
```

Wait for MM2 topic and group-offset checkpoints to catch up, then inspect:

```bash
make p7x-status
make p7x-plan P7X_TARGET=B
```

The plan does not mutate PostgreSQL, Kafka or HTTP traffic; it appends its decision and blocking reasons to the local Phase 7 audit log. It must report `GO` before starting a failover. It compares source and remote retained-log lengths per partition (not just absolute offsets, which may differ after retention), and requires translated offsets only for the payment consumer's actual topic. The offset gate also compares remaining consumer lag per partition, so an in-range but stale target offset is not accepted. If the plan reports `NO-GO`, inspect the specific WAL, MM2 topic, offset, or health gate rather than bypassing it. The watermark comparison is a lag gate, not a payload checksum; the run-scoped consumer receipt provides a separate end-to-end Kafka→PostgreSQL proof.

### 7.3.2 Controlled failover A → B

1. Freeze Region A application producers and stop the old consumer. The demo HTTP workload does not provide an application write-freeze API; this is an explicit operator action and must be enforced outside this coordinator.
2. Re-run `make p7x-plan P7X_TARGET=B` and confirm no new writes or lag have appeared.
3. Promote PostgreSQL B using the existing Phase 2 script. Its lab fence is a local SIGKILL of `pg-a`, not independent STONITH:

```bash
CONFIRM_WRITE_FREEZE=YES make pg-failover PG_MAX_LAG_BYTES=0
```

4. Keep application writes frozen in both Regions until the final HTTP commit, and ensure the old consumer is stopped. Change MM2 direction only after those controls are in place. The direction switch recreates only the MM2 service (`--no-deps`); it does not automatically restart a failed Kafka broker:

```bash
P7X_DIRECTION=B_TO_A \
P7X_CONFIRM_SOURCE_FROZEN=YES \
P7X_CONFIRM_CONSUMER_STOPPED=YES \
make p7x-kafka-direction
```

5. Run the integrated consumer against Kafka B and PostgreSQL B. Its default subscription includes `A.`-prefixed mirrored topics plus B-local topics, and it produces a new run-scoped probe to validate the B → PostgreSQL B path:

```bash
make p7x-consume P7X_DB_REGION=B P7X_KAFKA_REGION=B
```

6. Only after PostgreSQL B is the unique writer, MM2 is B→A, and the integrated consumer receipt is fresh, commit HTTP traffic:

```bash
make p7x-commit P7X_TARGET=B P7X_APPROVE=YES
```

### 7.3.3 Controlled failback B → A

1. While B is still the writable primary, re-seed the old Region A from B so A is a real standby again. This is a destructive replacement of the stopped A volume, but it does not reset the active B volume:

```bash
make pg-failback-prepare
```

2. Freeze Region B application producers and stop the integrated consumer. Re-run the read-only reverse plan and require `GO` before taking B offline:

```bash
make p7x-plan P7X_TARGET=A
```

3. Apply the PostgreSQL failback cutover. The script verifies B has no open transactions, stops B, waits until A has replayed B's final WAL LSN, and only then promotes A. Re-seed B from A to restore A→B physical replication:

```bash
CONFIRM_WRITE_FREEZE=YES make pg-failback-cutover
make pg-reseed-b
```

4. Keep application writes frozen in both Regions until the final HTTP commit, ensure the old B consumer is stopped, and attest that the new A-side producer path is still frozen. Switch Kafka replication back to A→B:

```bash
P7X_DIRECTION=A_TO_B \
P7X_CONFIRM_SOURCE_FROZEN=YES \
P7X_CONFIRM_CONSUMER_STOPPED=YES \
make p7x-kafka-direction
```

5. Verify both Kafka brokers and MM2 are running in `make p7x-status`. Run the integrated consumer against Kafka A and PostgreSQL A (this emits one controlled test probe while application producers remain frozen), then commit Router failback:

```bash
make p7x-status
make p7x-consume P7X_DB_REGION=A P7X_KAFKA_REGION=A
make p7x-commit P7X_TARGET=A P7X_APPROVE=YES
```

Resume application producers and consumers in the new active Region only after the Router commit succeeds; that application resume is an external operator action in this lab.

`p7x-commit` requires a fresh matching MM2 direction-attestation event as well as the fresh consumer receipt. The attestation records the operator's explicit confirmation; it does not independently detect whether producers or consumers were actually stopped.

### 7.3.4 Important semantics and limits

- `p7x-status` is read-only. `p7x-plan` is a pre-promotion readiness gate and expects both Kafka clusters to be reachable; it writes only a local audit record. `p7x-kafka-direction` changes MM2 configuration and recreates only the MM2 service without bringing up dependencies, then records a fresh operator attestation. `p7x-consume` runs a finite integrated consumer and creates a run-scoped receipt. `p7x-commit` requires a matching, recent direction attestation and a fresh consumer receipt before changing only HTTP routing. During a full source-region loss, the target broker and consumer→DB path are the hard serving gates; reverse MM2 may be unavailable until the old source is recovered.
- The coordinator is a **human-gated saga**, not a distributed transaction. PostgreSQL promotion and Kafka direction change cannot be atomically rolled back together. If a step fails, stop and inspect the actual DB roles, MM2 config/service, consumer offsets and Router; do not blindly rerun later steps.
- The integrated consumer proves that a run-scoped record on the selected Kafka cluster can write one idempotent payment effect into the selected PostgreSQL primary. It is a finite CLI worker, not a continuously running application deployment.
- `region-web` is still a static HTTP demo. Its HTTP health/marker proves route state, not that a business API process is itself using the PostgreSQL/Kafka path.
- The PostgreSQL pair, Kafka brokers and Kubernetes namespaces still share one Docker host and are not independent regions. The PG Phase 2 promotion is a lab SIGKILL simulation, not production fencing. MM2 single-broker replication factor 1 is not production durability. Topic watermark equality is not record-by-record payload reconciliation; the consumer receipt only proves the individual probe record and effect.
- Never use these scripts against production systems. Production needs independent regional control planes, tested STONITH/lease fencing, writer epochs, durable external audit, real producer/consumer freeze controls, idempotent orchestration state, Kafka ISR/replication-factor guarantees, and an end-to-end service deployment connected to its region-local data plane.

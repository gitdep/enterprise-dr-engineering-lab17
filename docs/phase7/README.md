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
make p7-failback P7_TARGET=A P7_APPROVE=YES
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

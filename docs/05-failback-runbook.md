# 05 – Controlled Failback Runbook

> Failback is a separate production change and risk decision. It is not an automatic reversal of failover. The current DR Region remains the authoritative production Region until every gate passes.

## Objective

Return production from the current DR Region (B) to the recovered former Primary (A), re-establish A→B protection, and leave the estate ready for the next disaster.

## Phase 0 – Decision: fail back, remain, or re-home

The executive/business owner and technical leads decide whether failback is beneficial. Do not fail back solely because Region A is reachable again. Consider root cause, security clearance, capacity, cost, location risk, provider status, maintenance window and likelihood of a second disruption.

## Phase 1 – Recovery assessment and security clearance

- Establish why Region A failed.
- Confirm the root cause is remediated, not merely hidden.
- For suspected cyber events, rebuild from trusted artifacts and use clean-room recovery; do not reconnect a potentially compromised environment.
- Rotate credentials and validate IAM/KMS/HSM policies as required.
- Validate network, DNS, certificates, WAF and third-party allowlists.
- Confirm cloud/database quotas and full failback capacity.
- Obtain Security, Infrastructure and Database clearance.

## Phase 2 – Rebuild A as a non-writer standby

- Keep Region B as the only production writer.
- Rebuild infrastructure from reviewed IaC.
- Deploy compatible application binaries/configuration from trusted artifacts.
- Restore independent monitoring and audit collection.
- Create empty/clean database standby from B or a consistent backup plus logs.
- Rebuild cache; do not copy cache as authoritative financial state.
- Prepare Kafka/event recovery without enabling side-effecting consumers.
- Validate external dependencies but keep production write routes disabled.

## Phase 3 – Reverse replication B→A

- Confirm B is the sole authoritative writer.
- Establish engine-specific replication from B to A.
- Validate log timeline/position compatibility; re-seed from a fresh base backup if required.
- Monitor received, durable and applied positions separately.
- Replicate or archive object data and required model/artifact data.
- Reconcile outbox, event IDs, Kafka offsets and external provider states.
- Keep A read-only/standby and B fully serving production.

## Phase 4 – Pre-cutover readiness

- Compare database watermarks, schema versions, checksums and ledger invariants.
- Validate balances against authoritative journals.
- Validate payment provider status for all unknown/pending intents.
- Confirm A has sufficient compute, database, network, KMS/HSM and PSP capacity.
- Run read-only and synthetic tests against A.
- Approve a change window and customer/partner communication.
- Prepare abort and re-failover paths.

## Phase 5 – Controlled cutover

Choose an engine-supported online transfer or a brief write-quiesce window. Do not invent dual-write behavior to reduce downtime.

1. Announce cutover and freeze unrelated changes.
2. Throttle or stop new financial writes as specified by the service design.
3. Drain in-flight transactions to a known safe state.
4. Stop side-effecting consumers/producers in the approved order.
5. Record final B transaction/log/event watermarks.
6. Wait until A has durably applied the required watermarks.
7. Verify ledger, payment and event invariants.
8. Fence B's old writer authority.
9. Transfer writer ownership/epoch to A.
10. Verify A can accept a controlled transaction.
11. Switch application connections/routing to A.
12. Gradually reopen traffic and monitor.

## Phase 6 – Stabilize and re-establish DR

- Validate business KPIs and transaction correctness.
- Confirm B is no longer a writer.
- Reconfigure replication A→B.
- Wait for standby to reach the new recovery target.
- Validate backup/PITR and cyber vault controls.
- Confirm both Regions have correct versions/configuration.
- Restore normal consumer ownership and scheduled jobs.
- Obtain Business, Finance/Risk, Database, Security, Platform and SRE sign-off.

## Abort criteria

Before writer transfer, abort by unfreezing writes in B and keeping B as Primary. After writer transfer, do not simply enable B. Treat any return as a new controlled failover: establish authority, determine A's committed transactions, replicate/reconcile, fence A and then promote B under the approved procedure.

## Completion criteria

A is the sole writer; B is a healthy standby; A→B replication is healthy; all transaction/event watermarks reconcile; traffic and background jobs are stable; backup and monitoring controls are restored; approvals and evidence are archived.

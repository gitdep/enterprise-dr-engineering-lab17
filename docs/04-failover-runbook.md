# 04 – Regional Failover Runbook

> This is a production-process template, not an executable cloud runbook. Fill in provider/database-specific commands, approvals, contacts, thresholds and evidence locations. The local simulator has a deliberately simplified control plane.

## Trigger

Use only when a regional event meets the approved DR declaration criteria and ordinary component/AZ recovery is insufficient or cannot meet the service RTO.

## Roles

- Incident Commander (IC): coordinates execution and timeline.
- Executive Incident Lead: business impact, external communications and enterprise decisions.
- SRE: detection, impact assessment, SLO and telemetry.
- Infrastructure: region/network/compute availability.
- Database: durable recovery point, fencing, promotion and consistency.
- Application: service readiness, retry/idempotency and dependency validation.
- Security: containment, identity, keys and cyber-event clearance.
- Risk/Finance: transaction correctness and acceptance of residual loss.

## Preconditions and guardrails

- Confirm event scope and affected business services.
- Confirm target Region and its independent control/access path.
- Confirm target capacity and third-party access/quota.
- Confirm the current writer and the exact consistency boundary.
- Determine whether Primary is truly unavailable, isolated, corrupted or merely unreachable from one control path.
- No promotion until the old writer is fenced or a quorum/lease mechanism proves it cannot accept writes.
- No RPO exception without explicit authority, quantified impact and recorded approval.
- If data integrity or compromise is uncertain, use the cyber/data recovery procedure rather than normal regional failover.

## Execution sequence

### 1. Detect and declare

- Open major incident and assign IC.
- Record UTC timestamps, symptoms, impacted services and evidence.
- Test from multiple independent probes and networks.
- Determine whether this is component, AZ, Region, network partition, data corruption or cyber incident.
- Declare DR under the approved authority matrix.

### 2. Contain and fence Primary

- Stop or isolate writes using the approved mechanism.
- Fence database/storage writer, credentials, network route or lease as appropriate.
- Increment/establish a new writer epoch where supported.
- Verify old writers reject writes.
- Preserve forensic evidence; do not destroy the failed environment.

### 3. Assess the recovery point

- Read primary and standby durable commit positions where possible.
- Record standby received/persisted/applied positions.
- Calculate the recoverable transaction watermark.
- Identify acknowledged but unreplicated transactions.
- List unknown payment/provider outcomes and pending outbox events.
- Compare actual RPO with approved RPO.
- Escalate any gap or uncertainty to Risk/Finance and executive authority.

### 4. Promote the target data plane

- Promote only the approved target replica/quorum leader.
- Verify database role and writer epoch.
- Ensure old writer remains fenced.
- Validate schema, journal sequence, checksums and business invariants.
- Verify required KMS/HSM keys and secrets.

### 5. Recover platform and application

Recommended dependency order (adapt to the actual graph):

1. Independent identity, KMS/HSM, secrets and certificates.
2. Network, DNS, ingress, WAF and service discovery.
3. Database and durable state services.
4. Messaging/schema registry/outbox infrastructure.
5. Authentication and customer identity.
6. Ledger, payment, wallet and core transaction APIs.
7. Fraud/risk controls and partner integrations.
8. Merchant/customer APIs.
9. Non-critical background jobs, analytics and AI workloads.

Keep non-critical consumers and side-effecting workers disabled until ownership, offsets and idempotency are verified.

### 6. Traffic cutover

- Run synthetic checks against the DR endpoint.
- Validate read-only flows first.
- Validate approved test transaction flows.
- Apply admission control and provider quotas.
- Shift traffic according to the approved routing mechanism.
- Do not rely on DNS TTL alone; account for cached resolution, connection pools, mobile clients and long-lived connections.

### 7. Business validation and stabilization

- Reconcile payment intents against provider/bank status.
- Validate ledger debit/credit and account balances.
- Validate order, reservation, settlement and refund state machines.
- Verify Kafka/outbox and background processing.
- Monitor latency, error rate, capacity, replication and customer impact.
- Confirm MBCO is met and communicate service state.

## Abort / stop conditions

- Writer fencing cannot be proven.
- Target data integrity is uncertain beyond approved risk.
- KMS/HSM or secrets unavailable.
- Critical payment provider route unavailable with no approved fallback.
- Ledger invariant fails.
- Duplicate external side effects are detected.
- Target capacity cannot support even the approved MBCO.

## Evidence to retain

Incident timeline, approval records, fencing proof, recovery-point report, database logs, transaction watermarks, routing changes, validation results, customer/business impact and actual RTO/RPO.

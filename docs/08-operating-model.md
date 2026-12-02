# 08 – DR Operating Model and Continuous Readiness

## Ownership

Every business service must have a service owner, technical owner, on-call team, recovery tier, RTO/RPO, runbook, tested dependencies and evidence location.

## Change management

Production changes must not silently invalidate DR. Release controls should verify:

- Artifact availability in both Regions.
- Configuration/schema compatibility.
- Database migration compatibility with standby and rollback/recovery.
- Secrets and certificate availability.
- Policy/network parity.
- Recovery automation compatibility.
- Model/runtime compatibility for AI services.

## Continuous signals

| Signal | Why it matters |
|---|---|
| Replication received/persisted/applied lag | Establish data recovery point |
| Last successful backup and restore test | Prove recoverability |
| Region capacity and quota | Prove failover can carry MBCO |
| IAM/KMS/HSM health | Prove recovered apps can access data |
| Artifact/config parity | Prevent deployment drift |
| Kafka event/offset watermarks | Prevent missing/duplicate side effects |
| External provider reachability/quota | Prove business path can execute |
| Synthetic business transactions | Prove service, not just infrastructure |
| DR runbook age and test date | Detect operational decay |

## Governance cadence

Set a risk-based schedule for backup validation, restore exercises, component failover, regional exercises, cyber recovery and executive BCP. The exact cadence must follow regulatory obligations, internal policy, criticality and architecture change rate.

## Capacity and cost

Model steady-state standby capacity, scale-up time, quota reservation, storage/replication cost, network egress, PSP quota and GPU availability. A low-cost standby is not useful if it cannot reach the required MBCO before the RTO expires.

## Incident closeout

After every real event or exercise: preserve the timeline, calculate actual objectives, reconcile data, document decision points, assign remediation owners, update runbooks/architecture, retest and report residual risk to leadership.

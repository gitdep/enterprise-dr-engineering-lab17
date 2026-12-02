# 00 – DR Program Charter

## Mission

Build and continuously prove the ability to recover critical fintech business services after component, Availability Zone, Region, data-corruption, cyber, and third-party failures. Recovery must preserve the agreed financial-data invariants, not merely make HTTP endpoints respond.

## Program principles

1. Business services are the unit of resilience; infrastructure components are dependencies.
2. Every critical service has a named business owner, technical owner, RTO, RPO, MBCO, and recovery runbook.
3. There is one authoritative writer for each financial consistency boundary unless a specifically engineered consensus/multi-writer design proves otherwise.
4. Replication is not backup. HA is not regional DR. Regional DR is not cyber recovery.
5. All recovery actions are observable, auditable, rehearsed, and reversible where technically possible.
6. Failback is a separately planned change, never an automatic reverse of failover.
7. DR capacity, external provider quotas, KMS/HSM, IAM, DNS, secrets, artifacts, and operational people are part of the recovery design.

## Scope

- Customer APIs, wallet, payment, transfer, ledger, card, merchant, identity, fraud, KYC/AML.
- Platform: Kubernetes, ingress, service mesh, DNS, IAM, secrets, observability, CI/CD, registry.
- Data: relational databases, object storage, Kafka/event streaming, Redis, search, warehouse.
- AI: model registry, weights, inference, vector indexes, feature stores, agent runtime and durable tool state.
- Security: immutable backup, isolated recovery zone, key recovery, forensic evidence.
- People/process: incident command, approvals, partner escalation, customer communication and regulatory reporting.

## Governance

| Role | Accountable for |
|---|---|
| Executive sponsor / CTO | Program funding, risk appetite, enterprise DR policy |
| Business service owner | BIA, MBCO, customer impact and business acceptance |
| Head of Platform | Cross-platform recovery architecture and dependency readiness |
| Head of SRE | RTO/RPO measurement, runbooks, exercises and incident operations |
| Infrastructure lead | Region/AZ/network/compute/storage capacity |
| Database lead | Replication, promotion, fencing integration, PITR and consistency |
| Application owner | Idempotency, state recovery and side-effect safety |
| Security lead | Containment, IAM/KMS/HSM, cyber recovery and clean-room approval |
| Data/AI platform lead | Event, model, feature, vector and agent-state recovery |
| Risk/Finance/Compliance | Financial integrity, regulatory applicability and risk acceptance |

Use a RACI per service and per destructive action. No single engineer should be able to unilaterally bypass data-loss, writer-fencing, or financial validation gates in production.

## Program gates

- G0: Charter and executive sponsor approved.
- G1: BIA, service inventory, dependency map and recovery objectives approved.
- G2: Architecture and risk treatment approved.
- G3: DR infrastructure and independent recovery dependencies ready.
- G4: Application/data recovery demonstrated in a non-production environment.
- G5: Failover, failback, cyber recovery and business exercises pass.
- G6: Production go-live and ongoing control ownership approved.

## Non-goals

This lab does not deploy to a cloud provider or operate live financial systems. It demonstrates core transaction and control-flow ideas locally. Cloud-specific implementation requires a selected provider, database engine, payment topology, security model and compliance assessment.

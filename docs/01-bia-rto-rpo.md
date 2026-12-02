# 01 – Business Impact Analysis and Recovery Objectives

## Start with business services

Inventory externally visible services before enumerating microservices. For each service, record:

- Business owner and technical owner.
- Customers, merchants, counterparties and regulatory obligations affected.
- Peak TPS, daily volume, seasonality and backlog growth.
- Critical time windows (cut-off, settlement, payroll, market hours).
- Dependencies: identity, ledger, database, messaging, network, KMS/HSM, PSP/bank, DNS, registry, model provider.
- Manual workaround and its safe throughput/duration.
- Maximum tolerable outage and data-loss tolerance.

## Definitions

- **RTO:** target maximum elapsed time from disruption to restoration of the agreed service level.
- **RPO:** target maximum data loss measured against a consistent recovery point. For financial systems, define acknowledged/committed transaction semantics explicitly.
- **MBCO:** minimum business service level that must be maintained during recovery.
- **WRT:** work recovery time after IT systems are restored, including validation and backlog processing.
- **RCO / consistency objective:** business invariants that must hold at recovery (e.g. no duplicate journal posting; debit equals credit).

## Illustrative service matrix

Values are design candidates only. Business, Risk, Finance and Compliance must approve actual objectives.

| Business service | Example tier | Candidate RTO | Candidate RPO | MBCO |
|---|---|---:|---:|---|
| Ledger posting | P0 | 1–5 min | 0 acknowledged writes | Safe posting or reject new writes |
| Wallet balance | P0 | 1–5 min | Rebuild from authoritative ledger | Read verified balance |
| Payment authorization | P0 | 1–5 min | Preserve confirmed state; reconcile unknowns | Safe authorize/status inquiry |
| Customer authentication | P0/P1 | 5 min | Identity-specific | Secure login/step-up |
| Fraud decisioning | P0/P1 | 1–5 min | Risk-policy-dependent | Rules fallback / hold risky flows |
| KYC/AML | P1 | 15–30 min | Policy-dependent | Queue or manual review |
| Merchant portal | P1 | 5–15 min | Recoverable config/state | Essential merchant operations |
| Notifications | P2 | 30 min | Replayable | Queue and deliver later |
| Warehouse/BI | P2/P3 | 4–24 hr | 1–24 hr | Delayed reports |
| AI inference | P1/P2 by use case | 5–30 min | Model/version integrity | Approved fallback model/rules |

## BIA method

1. Interview business owners and operations.
2. Estimate financial, customer, legal, operational and reputational impact by outage duration.
3. Identify critical time windows and dependencies.
4. Define MBCO and manual workaround constraints.
5. Estimate backlog growth and drain time.
6. Assign service tier and recovery order.
7. Obtain formal business/risk approval.
8. Revisit after major product, architecture, provider or regulatory changes.

## Dependency mapping

Map business service → application capability → data store → network/security dependency → third party. Include control-plane dependencies and people/process. A service is not DR-ready if it depends on a single-region KMS, identity provider, artifact registry, DNS account, observability platform or approval path that is unavailable during the incident.

## Financial correctness invariants

- A confirmed transaction is not silently lost.
- One idempotency key produces at most one business effect.
- Ledger debit and credit entries balance.
- Reversal is a new compensating entry, not destructive mutation.
- Payment-provider status is reconciled before retrying unknown outcomes.
- Reservation/settlement/order state machines remain valid.
- Every recovery exception has an owner, evidence and risk approval.

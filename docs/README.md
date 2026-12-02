# Documentation Index

| Document | Purpose |
|---|---|
| [00 – Program Charter](00-program-charter.md) | Scope, governance and program gates |
| [01 – BIA and RTO/RPO](01-bia-rto-rpo.md) | Business impact, criticality and objectives |
| [02 – Reference Architecture](02-reference-architecture.md) | Primary, DR and cyber recovery topology |
| [03 – Data Integrity](03-data-integrity.md) | Replication semantics, writer authority and ledger invariants |
| [04 – Failover Runbook](04-failover-runbook.md) | Regional DR activation procedure |
| [05 – Failback Runbook](05-failback-runbook.md) | Reverse replication and controlled return |
| [06 – Cyber Recovery](06-cyber-recovery.md) | Immutable backup and clean-room restoration |
| [07 – Testing and Exercises](07-testing-and-exercises.md) | Component, Region, cyber and failback tests |
| [08 – Operating Model](08-operating-model.md) | Continuous readiness and change governance |
| [09 – AI Platform DR](09-ai-platform-dr.md) | GPU, model, vector and agent-state recovery |
| [10 – Production Gap Analysis](10-production-gap-analysis.md) | Explicit boundary between lab and production |
| [11 – Lab Exercises](11-lab-exercises.md) | Hands-on practice path |
| [12 – Implementation Backlog](12-implementation-backlog.md) | Next integration epics and definition of done |
| [Kafka Phase 5 / 5A / 5B / 5C](kafka/README.md) | Multi-region replication, replay, offsets, idempotency, measured RPO, consumer crash recovery and controlled failback |
| [ADR 0011](adr/0011-kafka-replication-lag-rpo-measurement.md) | Dedicated Kafka probe topic and measured replication RPO method |
| [ADR 0012](adr/0012-kafka-consumer-crash-recovery.md) | At-least-once consumer crash window and idempotent database recovery |
| [ADR 0013](adr/0013-kafka-controlled-failback.md) | Direction-exclusive B→A reverse replication, translated offset handoff and A→B restoration |
| [Kubernetes Multi-Region + Terraform + GitOps – Phase 6](kubernetes-multiregion/README.md) | MacBook-friendly one-cluster/two-namespace profile plus optional full two-cluster topology, Terraform and Argo CD GitOps |
| [Phase 6 production Terraform boundary](kubernetes-multiregion/production-terraform-boundary.md) | Cloud-provider module sequence and production state/security requirements |
| [ADR 0014](adr/0014-kubernetes-multiregion-gitops.md) | Two independent Kubernetes clusters, Terraform ownership and per-region GitOps reconciliation |
| [ADR](adr/) | Design decisions and trade-offs |


## PostgreSQL Native DR Lab – Phase 2

- [PostgreSQL Phase 2 overview](postgres/README.md)
- [Physical streaming replication](postgres/01-streaming-replication.md)
- [Failover runbook](postgres/02-failover-runbook.md)
- [Failback runbook](postgres/03-failback-runbook.md)
- [Production hardening gap](postgres/04-production-hardening.md)


## PostgreSQL Synchronous Quorum Lab – Phase 3

- [PostgreSQL Phase 3 overview](postgres-quorum/README.md)
- [Synchronous replication and quorum semantics](postgres-quorum/01-synchronous-replication.md)
- [Fencing and promotion](postgres-quorum/02-fencing-and-promotion.md)
- [Failback and pg_rewind](postgres-quorum/03-failback-and-pg-rewind.md)
- [Production gap analysis](postgres-quorum/04-production-gap-and-fencing.md)


Phase 6 local profile tradeoffs are recorded in [ADR 0015](adr/0015-phase6-local-lite-profile.md).

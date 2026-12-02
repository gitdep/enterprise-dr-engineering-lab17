# 10 – Production Gap Analysis: Simulator vs Real Platform

The repository contains two distinct teaching environments: Phase 1 models lifecycle/control flow with two SQLite files and a local JSON authority file; Phase 2 adds PostgreSQL 18.7 physical WAL streaming replication using local Docker Compose. Neither phase is a production implementation.

| Capability | In this lab | Required for production |
|---|---|---|
| Regions | Local A/B directories | Independent cloud accounts/projects/regions or sites |
| Writer authority | Single local JSON file | Quorum/lease/consensus plus enforceable fencing at data plane |
| Database | Phase 1: SQLite files; Phase 2: PostgreSQL 18.7 primary/standby in one Docker host | Production engine topology, multi-AZ/region durability, backup/PITR, tested promotion |
| Replication | Phase 1: app-level event copy; Phase 2: native physical WAL streaming, slots, receive/replay LSN | Independent-region replication, approved sync/quorum semantics, durable WAL archive and RPO proof |
| RPO gate | Transaction sequence gap | Commit semantics, LSN/SCN, acknowledged transaction watermark and approved risk process |
| Ledger | Double-entry demo journal | Production ledger controls, authorization, audit, reconciliation, access separation |
| Network | No real network isolation | VPC/VNet, routing, firewalls, private connectivity, DNS, DDoS |
| Kubernetes | Not deployed by simulator | Independent regional clusters, CNI/CSI, quotas, policies and recovery |
| Kafka | Outbox table only | Replication/replay topology, offsets, ordering, schemas, duplicate safety |
| Redis | Not implemented | Cache rebuild/replication strategy; no authoritative money state |
| KMS/HSM | Not implemented | Regional key availability, dual control, HSM/provider design |
| Payment provider | Simulated ledger transfer only | PSP/bank contracts, status inquiry, idempotency, callbacks and quota |
| Observability | CLI output | Independent telemetry, alerts, SLOs and audit |
| Cyber recovery | Local snapshot only | Immutable vault, separate identity, clean room, forensic and restore controls |
| Failback | Phase 1: simulator copy; Phase 2: `pg_basebackup` re-seed, reverse streaming, LSN gate and re-seed back | Production writer ownership, fencing, connection draining, multi-region validation and business sign-off |
| Concurrency | Single-process lab assumptions | Race-safe distributed coordinator and transactional guarantees |
| Compliance | Not implemented | Legal/compliance mapping, evidence, retention and independent audit |

## Mandatory production design decisions

Before writing cloud automation, select and document:

1. Cloud/hybrid provider and region geography.
2. Database engine and precise replication/commit semantics.
3. Writer authority and fencing design.
4. Financial transaction state machine and external reconciliation.
5. Messaging replication/replay approach.
6. KMS/HSM, IAM, break-glass and backup separation.
7. DNS/global routing and client connection behavior.
8. Capacity/quota including third-party providers and GPUs.
9. RTO/RPO/MBCO and regulatory applicability.
10. Failover, abort, failback and cyber recovery authorities.

Do not adapt the local simulator's `control.json` into a production control plane. It has no quorum, fault tolerance, tamper resistance or independent failure domain.

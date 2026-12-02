# ADR 0009: Patroni with etcd v3 for PostgreSQL HA orchestration

- Status: Accepted for Phase 4 lab
- Date: 2026-11-29

## Context

Phases 1–3 model or implement replication, synchronous commit quorum, manual promotion, local fencing exercises and controlled failback. They do not provide a continuously running HA controller or independent distributed leader authority.

## Decision

Add a separate Phase 4 topology with:

- Three Patroni-managed PostgreSQL 18.7 members.
- Three etcd 3.5.21 members using the v3 API as the DCS.
- Patroni 4.1.5 on every PostgreSQL member.
- HAProxy role-aware read/write routing based on Patroni's `/primary` REST endpoint.
- `use_pg_rewind`, data checksums and `wal_log_hints` for former-primary rejoin.
- Synchronous quorum mode enabled dynamically only after all three database members have joined, avoiding a strict-sync bootstrap deadlock before a standby exists.

The etcd quorum and PostgreSQL synchronous commit quorum are separate mechanisms. The lab configures three etcd members (majority = two) and PostgreSQL quorum mode requiring one synchronous acknowledgement.

## Consequences

- Patroni manages leader-lock renewal, candidate eligibility, promotion, replica follow and planned switchover.
- HAProxy gives clients a stable read/write endpoint independent of the current leader node.
- Strict synchronous mode may block writes when no eligible synchronous standby exists; this is an explicit availability trade-off.
- The local Docker topology is single-host and watchdog/fencing is disabled. It cannot prove production split-brain safety or independent fault-domain quorum.
- Production adoption still requires TLS, DCS authentication, protected Patroni REST APIs, independent fencing/watchdog, multi-AZ placement, secrets management, backup/PITR and rehearsed recovery procedures.

## Alternatives considered

- Keep manual scripts from Phase 3: rejected because they do not provide continuous leader management or automated failover.
- Use PostgreSQL quorum alone: rejected because WAL commit quorum is not a distributed leader-election service.
- Use Kubernetes DCS: deferred; the current lab is Docker Compose and deliberately introduces etcd explicitly so its consensus role is observable.

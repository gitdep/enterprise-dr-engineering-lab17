# ADR 0005 – PostgreSQL Physical Replication for Phase 2

- Status: Accepted for local lab
- Date: 2026-11-29

## Context

Phase 1 is a deterministic SQLite simulator. Phase 2 needs a real database engine to teach WAL replication, receive/replay lag, promotion, re-seeding, reverse replication and failback.

## Decision

Use PostgreSQL 18.7 physical streaming replication with Docker Compose:

- Region A starts as primary.
- Region B is initialized via `pg_basebackup -R` and a physical replication slot.
- Replication is asynchronous by default so the lag/RPO gate is observable.
- Failover is manual and lab-only.
- The former primary is re-seeded from the current writer for failback.
- After failback, the other Region is re-seeded to restore A→B standby topology.

## Rationale

Physical replication is the native PostgreSQL primary/standby mechanism and is suitable for demonstrating WAL timelines and promotion. `pg_basebackup -R` creates the standby signal and recovery connection settings. It avoids pretending that logical replication is equivalent to a physical HA standby.

## Consequences

- The lab demonstrates real PostgreSQL behavior but is not multi-region production infrastructure.
- Async replication has a data-loss window; a sampled zero LSN gap is not an RPO=0 guarantee.
- Compose container stop is not production fencing.
- Production needs quorum/lease/fencing, TLS, independent backups/PITR, security separation, monitoring and end-to-end financial reconciliation.

## References

- https://www.postgresql.org/docs/18/warm-standby.html
- https://www.postgresql.org/docs/18/app-pgbasebackup.html
- https://www.postgresql.org/docs/18/runtime-config-replication.html

# ADR 0006 — Use PostgreSQL `ANY 1` Synchronous Standby Quorum in Phase 3 Lab

- Status: Accepted for the disposable lab
- Date: 2026-11-29

## Context

Phase 2 used asynchronous physical streaming replication. A sample zero-byte WAL gap demonstrated catch-up at one moment, but did not demonstrate synchronous commit acknowledgement.

## Decision

Phase 3 uses three PostgreSQL 18.7 nodes: one primary and two physical standbys. The primary is configured with:

```conf
synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'
synchronous_commit = on
```

The application role defaults to `synchronous_commit=on`. The integration test proves one standby outage can be tolerated and writes wait/time out when both standbys are unavailable.

## Consequences

- At least one candidate standby must flush WAL before a critical commit is acknowledged.
- One standby can be unavailable while the other satisfies the acknowledgement requirement.
- With neither candidate available, writes wait; the service trades write availability for the configured durability policy.
- This policy does not guarantee every acknowledged commit is present on both standbys. It is not a substitute for business-specific failure modelling.
- PostgreSQL's quorum acknowledgement is not leader election or fencing.

## Alternatives considered

- Async replication: rejected for this phase because Phase 2 already demonstrates it and it does not wait for remote durable WAL.
- `ANY 2 (pg_b, pg_c)`: stronger remote copy count for each acknowledged commit, but writes cannot proceed when either standby is unavailable. Kept as a documented configuration variant for a stricter failure model.
- Distributed SQL/consensus database: out of scope for this PostgreSQL-native hardening phase.

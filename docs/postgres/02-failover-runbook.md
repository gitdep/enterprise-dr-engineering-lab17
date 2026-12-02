# PostgreSQL Failover Runbook – Local Lab

> Lab-only procedure. Do not run against production.

## Preconditions

- pg-a is the only writable primary.
- pg-b is in recovery and streaming from pg-a.
- The application write freeze is acknowledged and there are no open transactions.
- Replication lag is inside the lab's configured byte-gap gate.
- The current topology and test data are disposable.
- Operator understands that asynchronous replication cannot guarantee zero loss for acknowledged transactions.

## Steps

1. Capture primary flush LSN and standby replay LSN.
2. Calculate `pg_wal_lsn_diff(primary_flush_lsn, standby_replay_lsn)`.
3. Abort if the byte gap exceeds the configured limit.
4. Simulate hard loss by killing the local pg-a container.
5. Confirm pg-a is no longer running.
6. Promote pg-b using `pg_ctl promote -w`.
7. Confirm `pg_is_in_recovery() = false` on pg-b.
8. Validate ledger entries and balances.
9. Only then write to pg-b.

## Abort conditions

- pg-a still appears running.
- pg-b is not in recovery before promotion.
- Observed WAL gap exceeds gate.
- Promotion command times out or `pg_is_in_recovery()` remains true.
- Financial validation fails.

## Production gap

A local `docker compose kill` only stops a container on one Docker host. Production fencing must use a failure-domain-independent mechanism (for example, a quorum/lease or cloud/storage fencing mechanism) and the application/data plane must reject stale writer epochs. Do not rely solely on DNS changes or a human's belief that the former primary is down.

# Synchronous Replication and Quorum Semantics

## Design in this lab

The initial primary (pg-a) names two candidate physical standbys and requires one synchronous acknowledgement:

```conf
synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'
synchronous_commit = on
```

Both standbys use an explicit `application_name` (`pg_b` and `pg_c`) in `primary_conninfo`. The value must match the standby name in `synchronous_standby_names`.

## Commit path

```text
Application        Primary A           Standby B       Standby C
    |                  |                    |                |
    | BEGIN/WRITE      |                    |                |
    |---------------->|                    |                |
    |                  | WAL flush local    |                |
    |                  |------ WAL -------->|                |
    |                  |------ WAL ------------------------->|
    |                  |                    |                |
    |                  |<--- flush ACK -----|                |
    |                  |                    |                |
    |<-- COMMIT ACK ---|  (ANY 1 satisfied) |                |
```

For `synchronous_commit=on`, the standby acknowledgement corresponds to WAL being flushed to durable storage on the standby. It does not wait for standby replay to become visible to standby queries; `remote_apply` is the setting that waits for replay/application.

## `ANY 1` vs `ANY 2`

| Policy | Normal (B+C) | One standby unavailable | Both unavailable | Copy count for each acknowledged commit |
|---|---|---|---|---|
| `ANY 1 (B,C)` | Write after either one replies | Writes continue using remaining candidate | Writes wait/block | Primary + at least one standby |
| `ANY 2 (B,C)` | Write after both reply | Writes wait/block | Writes wait/block | Primary + both standbys |

Do not call the first policy “zero data loss under every possible two-node failure.” `ANY 1` does not put every acknowledged commit on both standbys. It is designed for an explicit failure model and must be combined with a failover selection policy that chooses the most advanced eligible copy.

## Why sync_state says `quorum`

`pg_stat_replication.sync_state='quorum'` means that the peer is one of the candidates in the `ANY` group. It does not mean every commit has already been acknowledged by that specific peer. Inspect `flush_lsn`/`replay_lsn` and the synchronous commit policy as well.

## Configuration audit

```sql
SHOW synchronous_commit;
SHOW synchronous_standby_names;

SELECT application_name, state, sync_state,
       sent_lsn, write_lsn, flush_lsn, replay_lsn
FROM pg_stat_replication;

SELECT rolname, rolconfig
FROM pg_roles
WHERE rolname = 'dr_app';
```

The `dr_app` role default is `synchronous_commit=on` for this lab. PostgreSQL permits per-session/per-transaction durability settings where allowed, so production application code and connection configuration must not downgrade critical writes. Split low-durability workloads into separate roles/services rather than allowing one generic app credential to choose arbitrary durability.

## Operational consequences

Synchronous replication adds a network acknowledgement dependency to commit. A slow or unreachable sync candidate can increase commit latency or block writes depending on the quorum policy and current candidates. The application must use finite request/statement deadlines, preserve idempotency, and distinguish “client timed out” from “transaction definitely rolled back.” A timeout on COMMIT can leave outcome ambiguity; query by idempotency key before retrying a financial operation.

## No-quorum lifecycle test semantics

The integration test disconnects both standbys, starts a single application INSERT
in a background client, and observes the backend in `pg_stat_activity` waiting
for synchronous replication (`SyncRep` / `WaitForStandbyConfirmation`). A separate
reader verifies the probe row is not visible while the commit is waiting. The test
then reconnects one standby, waits for the candidate to become streaming/quorum,
and verifies that the pending commit completes exactly once.

Do not use `statement_timeout` as proof that a synchronous COMMIT rolled back.
A cancellation while waiting for synchronous replication can cancel the wait after
the commit record is durable locally; clients must treat a timed-out COMMIT as an
ambiguous outcome and reconcile by idempotency key or transaction marker.

# PostgreSQL Failback Runbook – Local Lab

> Lab-only procedure. Region B is the authoritative writer after failover. Region A must not be allowed to write during re-seed or synchronization.

## Phase 1 – Assess and clear old Region A

- Identify and resolve the original failure.
- Complete security clearance if compromise/corruption is suspected.
- Stop/fence pg-a.
- Confirm the data volume is disposable because it will be re-seeded.
- Verify pg-b is the only writable primary.

## Phase 2 – Re-seed A from B

- Drop only an inactive old physical slot if it exists.
- Run `pg_basebackup` from pg-b into the stopped pg-a data volume.
- Create a new physical replication slot.
- Write `standby.signal` / `primary_conninfo` with `-R`.
- Store upstream password in `.pgpass` (0600).
- Start pg-a and confirm `pg_is_in_recovery() = true`.
- Wait until A replays through B's captured flush LSN.
- Validate ledger data in both regions.

## Phase 3 – Controlled cutover B → A

- Freeze application writes to B; confirm queues/workers cannot create new side effects.
- Confirm there are no open transactions on B.
- Capture B's final `pg_current_wal_flush_lsn()` after the write freeze.
- Stop B to fence its writer process in this local lab.
- Verify A's `pg_last_wal_replay_lsn()` is at or beyond the final LSN.
- If it is not, abort; do not promote A.
- Promote A and verify `pg_is_in_recovery() = false`.
- Run financial validation before opening writes.

## Phase 4 – Re-establish B as standby

- Keep B stopped.
- Re-seed B from A using a new physical replication slot.
- Start B and confirm it is in recovery.
- Confirm A's `pg_stat_replication` shows B streaming.
- Validate ledger data on both Regions.

## Abort and recovery rules

- Before B is stopped: abort by leaving B as primary; investigate A re-seed/replication.
- After B is stopped but before A is promoted: restart B only after confirming it remains the authoritative consistent writer; A must remain standby.
- After A is promoted: the old B is not a safe rollback target. Any return to B is a new controlled failover based on current A data; re-seed B from A first.
- Never run two writable Regions for the same ledger.
- A successful DNS cutover does not prove financial consistency.

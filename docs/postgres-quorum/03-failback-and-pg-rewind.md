# Failback and `pg_rewind`

## Objective

After A→B failover, B is the current production primary. A may contain an obsolete/divergent timeline. Failback must turn A into a standby of B first, copy all B-side transactions to A, then transfer writer authority under a controlled write freeze. It is not a DNS reversal.

## Rejoin the old primary

`pg_rewind` synchronizes a target PostgreSQL cluster whose timeline diverged from the current source. For the lab:

```bash
# B is the current writer; A must be stopped/fenced.
make pgq-failback-prepare
```

The helper:

1. Verifies B is the current primary and A is stopped.
2. Creates a physical replication slot on B.
3. Runs `pg_rewind` against A's data directory using B as the live source.
4. Writes standby recovery configuration and a stable application name.
5. Configures A to follow B's latest timeline.
6. Starts A as standby and waits for replay catch-up.
7. Verifies A is in recovery and B sees it as a quorum candidate.

## Preconditions for `pg_rewind`

- Target is stopped and independently fenced. A clean shutdown is preferred. In this lab, the failover intentionally uses SIGKILL; PostgreSQL 18 `pg_rewind` then performs its default single-user crash-recovery preflight. The lab wrapper removes the resulting stale `postmaster.pid` only after verifying the old container is stopped and no running container mounts the target volume.
- Source is the current primary and accepts connections.
- Target and source share the same PostgreSQL cluster ancestry.
- `wal_log_hints=on` or data checksums were enabled when the cluster was initialized.
- `full_page_writes=on`.
- WAL from the timeline divergence point is available locally or in the configured archive.
- A failed `pg_rewind` is treated as an invalid target data directory; take a fresh base backup rather than assuming it can be restarted.

PostgreSQL copies configuration files from the source as part of rewind. Recheck `postgresql.auto.conf`, `primary_conninfo`, replication slots, quorum config, TLS paths and other region-specific files before restarting the target.

## Controlled B→A cutover

1. Generate any final test writes on B and wait until A has replayed them.
2. Freeze the application write role and drain sessions.
3. Capture B's final flush LSN.
4. Wait for A to replay through that exact LSN.
5. Fence/stop B.
6. Promote A.
7. Rewire C to follow A.
8. Rewind B from A and restart it as a standby.
9. Wait for both B and C to become quorum candidates on A.
10. Enable application writes on A only after topology and ledger validation pass.

If any gate fails before writer transfer, abort and keep B as the authoritative primary. If the old writer has already been fenced or the new writer promoted, recovery must use the recorded writer epoch and final WAL position; do not restart both nodes as writable primaries.

## Return to the original DR topology

The completed state is:

```text
pg-a: primary, synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'
pg-b: standby following pg-a
pg-c: standby following pg-a
```

Both standbys must be streaming and visible as `sync_state='quorum'`. The ledger must validate on all three nodes. Keep the current writer and standby mapping in an auditable recovery record.


## Local-lab recovery from a SIGKILL-stale `postmaster.pid`

The Phase 3 fencing exercise uses `SIGKILL` against a disposable Docker container.
The container is stopped, but its named volume can retain `PGDATA/postmaster.pid`.
PostgreSQL 18 `pg_rewind` normally attempts single-user crash recovery when the
target was not shut down cleanly. That recovery process cannot start if the stale
PID file remains. The local-lab wrapper therefore verifies all of the following
before allowing cleanup: (1) the target Compose service is stopped, (2) local
fence evidence matches the exact stopped container ID, and (3) `docker ps` reports
no running container mounting the target named volume. It then passes
`TARGET_FENCED=YES` to the maintenance helper, which validates the PID file's
recorded data-directory path and removes only that stale `postmaster.pid` before
invoking `pg_rewind`.

Do not manually delete `postmaster.pid` from a production data directory. Production
requires independent STONITH/storage/network fencing and proof that no PostgreSQL
process can access the target volume. If `pg_rewind` fails after it has begun
modifying the target, treat that target data directory as unusable and take a
fresh base backup from the current primary. PostgreSQL's documentation explicitly
warns that a failed rewind can leave the target data directory unrecoverable.

Reference: [PostgreSQL 18 pg_rewind documentation](https://www.postgresql.org/docs/18/app-pgrewind.html).

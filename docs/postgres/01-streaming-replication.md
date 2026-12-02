# PostgreSQL Physical Streaming Replication

## Why physical replication in this phase

The lab starts with physical WAL streaming because it reproduces a PostgreSQL primary/standby recovery topology, including timeline promotion and base-backup re-seeding. Logical replication is not a drop-in substitute for a physical DR standby: it has different DDL, sequence, large-object, slot, transaction and failover semantics.

The lab pins both nodes to PostgreSQL 18.7. PostgreSQL 18 is a supported major version; both regions must be kept on a compatible major version and preferably the same minor release. See the official [versioning policy](https://www.postgresql.org/support/versioning/).

## Primary settings

The Compose command configures:

```text
wal_level=replica
max_wal_senders=10
max_replication_slots=10
wal_keep_size=512MB
max_slot_wal_keep_size=2GB
hot_standby=on
wal_log_hints=on
password_encryption=scram-sha-256
```

These are teaching values only. Size WAL retention, sender count, slots, disk and network from measured WAL generation, standby outage duration and restore time. Replication slots prevent required WAL from being removed but can retain enough WAL to fill `pg_wal`; `max_slot_wal_keep_size` caps this risk and may require a standby re-seed if a slot is invalidated.

## Base backup and standby bootstrap

The standby wrapper runs:

```bash
pg_basebackup \
  --host=pg-a \
  --username=dr_repl \
  --pgdata="$PGDATA" \
  --format=plain \
  --wal-method=stream \
  --checkpoint=fast \
  --create-slot \
  --slot=region_b_slot \
  --write-recovery-conf \
  --progress
```

`-R`/`--write-recovery-conf` creates `standby.signal` and records connection settings in `postgresql.auto.conf`. The password is stored in a mode-0600 `.pgpass` file, not in the repository. `pg_basebackup` requires replication privileges and an HBA rule that permits replication connections. See the official [pg_basebackup documentation](https://www.postgresql.org/docs/18/app-pgbasebackup.html).

## Observe replication at three positions

On primary:

```sql
SELECT application_name, state, sync_state,
       sent_lsn, write_lsn, flush_lsn, replay_lsn,
       write_lag, flush_lag, replay_lag
FROM pg_stat_replication;
```

On standby:

```sql
SELECT pg_is_in_recovery(),
       pg_last_wal_receive_lsn(),
       pg_last_wal_replay_lsn(),
       pg_last_xact_replay_timestamp();
```

Interpretation:

- `sent_lsn`: WAL sent by the primary sender.
- `write_lsn`: WAL written by standby receiver.
- `flush_lsn`: WAL flushed to durable storage on standby.
- `replay_lsn`: WAL applied by standby recovery process.

A difference between sent, received/flushed, and replayed WAL helps distinguish network/receive lag from replay pressure. PostgreSQL documents these monitoring positions and the use of `pg_stat_replication` / `pg_stat_wal_receiver` in its [warm standby guide](https://www.postgresql.org/docs/18/warm-standby.html).

## Asynchronous vs synchronous replication

This lab intentionally uses asynchronous replication so lag can be observed and a promotion gate can be exercised. PostgreSQL streaming replication is asynchronous by default. A primary can acknowledge a commit before the standby has received or replayed it, leaving a data-loss window on catastrophic primary loss.

Synchronous replication can wait for a configured standby to confirm WAL receipt/flush; `synchronous_commit=remote_apply` waits for replay. The latency cost includes at least the round-trip time to the synchronous standby. Design `synchronous_standby_names`, `synchronous_commit`, failure behavior, quorum placement and availability tradeoffs explicitly. Do not equate synchronous replication to a cross-region quorum guarantee without analyzing what acknowledgement means and what failures it covers.

See [PostgreSQL synchronous replication](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION).

## Important version and upgrade rule

Physical WAL streaming between different major PostgreSQL versions is not supported as a general upgrade path. Keep primary and standby on the same major version and coordinate minor updates. PostgreSQL documentation recommends keeping primary and standby release levels aligned.

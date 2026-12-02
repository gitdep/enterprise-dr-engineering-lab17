# ADR 0008 — Rejoin a Divergent Former Primary with `pg_rewind`

- Status: Accepted for the lab
- Date: 2026-11-29

## Context

After promotion, the old primary and new primary have diverged timelines. Restarting the old primary as a writer would create split-brain; attaching it as a standby without reconciling divergence is unsafe.

## Decision

The lab stops the old primary and uses `pg_rewind` against the current writer, then starts the target with `standby.signal`, a new replication slot and `recovery_target_timeline='latest'`. If the rewind cannot complete, the documented fallback is a fresh base backup.

## Consequences

- The target must be stopped.
- The cluster must have `wal_log_hints=on` or init-time data checksums, and `full_page_writes=on`.
- WAL from the divergence point must be available.
- The target configuration must be reviewed after rewind because config files are copied from the source.
- A failed rewind can leave the target unusable; it must not be restarted as a primary.

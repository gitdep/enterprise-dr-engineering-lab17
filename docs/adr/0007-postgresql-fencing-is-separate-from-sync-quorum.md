# ADR 0007 — Treat Fencing and PostgreSQL Sync Quorum as Separate Controls

- Status: Accepted
- Date: 2026-11-29

## Context

Synchronous standby acknowledgement protects WAL durability according to the configured commit policy. It does not revoke the old primary's ability to accept writes after a network partition or recovery.

## Decision

The lab makes the distinction explicit:

- PostgreSQL `ANY` handles commit acknowledgement from synchronous standby candidates.
- The local fence script disables the lab application role and stops the Docker container through the Docker host.
- The local promotion script requires fence evidence and a replay watermark.
- The documentation requires a production design to supply independent leader authority, external fencing and stale-writer rejection.

## Consequences

The lab may teach the sequence and safety gates, but the host-level fence must never be reused as production STONITH. Production adoption requires a separately validated HA authority and enforcement at every write path.

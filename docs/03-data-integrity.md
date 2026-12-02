# 03 – Data Integrity, Writer Authority and Recovery Points

## Replication is not a consistency guarantee by itself

For each datastore, document:

- Commit acknowledgement semantics (local flush, remote flush, quorum commit, etc.).
- Replication mode and failure behavior.
- Recovery point identification (LSN/SCN/binlog position, transaction ID, event offset).
- Whether the replica has received, persisted and applied the log record.
- Maximum observed and worst-case lag.
- What happens during network partition.
- Who may promote and how stale writers are fenced.

Do not advertise RPO=0 unless the selected failure model and commit path prove that every acknowledged transaction survives the defined failures.

## Writer authority

A production design needs a writer-ownership mechanism independent of a failed Region. Options depend on the database/platform: consensus/quorum, leases with fencing tokens, storage fencing, managed database promotion controls, or a carefully designed combination.

Every write path must reject stale epochs/fencing tokens. A DNS update or application environment variable alone is not a sufficient split-brain defense.

## Transaction lifecycle

Payment and transfer systems must model at least:

- Request intent and unique idempotency key.
- Durable internal transaction ID.
- External provider reference.
- PENDING / UNKNOWN / SUCCEEDED / FAILED / REVERSED states.
- Callback authentication and replay handling.
- Status inquiry before retry after timeout.
- Outbox/inbox or equivalent durable event publication/consumption.
- Reconciliation and compensating transaction paths.

## Ledger invariants

- Double-entry postings balance per journal/batch.
- Entries are append-only; correction uses reversal/compensation.
- Unique constraints prevent duplicate posting.
- Balance projections are rebuildable from authoritative entries.
- Recovery compares transaction watermarks, journal sequences, hashes/checksums and account balances.

## Event-stream recovery

For Kafka or equivalent, document topic replication, partition key, ordering boundary, producer idempotence, transaction semantics, consumer offsets, consumer-group ownership, schema registry, DLQ and replay controls. “Exactly once” is scoped to a specific processing boundary and does not automatically cover external side effects.

## Recovery-point decision

At failover time, assemble a signed recovery-point report:

- Last primary durable commit position.
- Last DR durable and applied position.
- Acknowledged transaction watermark.
- Pending/unknown external payment intents.
- Event/outbox watermark and consumer offsets.
- Estimated data gap and affected services.
- Decision authority and accepted residual risk.

If the recovery point cannot be established, stop and use the approved unknown-data procedure; do not silently assume zero data loss.

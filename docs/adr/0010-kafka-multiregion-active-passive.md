# ADR 0010 – Kafka multi-region active/passive replication and idempotent sink

- Status: Accepted for Phase 5 lab
- Date: 2026-11-29

## Context

The DR program needs a repeatable event-stream recovery exercise in addition to PostgreSQL database replication. Kafka replication across independent clusters is asynchronous and does not provide cross-region writer authority. Consumer offsets are group/topic/partition state and can be translated by MirrorMaker 2, but that translation can lag the source event stream.

## Decision

1. Model Region A as active and Region B as passive.
2. Use one-way Apache Kafka MirrorMaker 2 flow `A->B`; keep the default source-cluster topic prefix (`A.<topic>`) on Region B.
3. Explicitly include the recovery consumer group and enable offset checkpoints, offset-sync metadata and target group-offset synchronization.
4. Keep Kafka auto-commit disabled. Commit the application database transaction before committing the consumed Kafka offset.
5. Protect the payment effect with a database uniqueness constraint on `idempotency_key`, retain `event_id` and a canonical payload SHA-256 fingerprint, and fail closed if an idempotency key is reused with different content.
6. Keep the local lab at one broker per region with replication factor one; make the single-host limitation explicit and prohibit interpreting this as production HA.
7. Require an independent Region A writer fence and an operator-approved authority handoff before Region B accepts writes.

## Consequences

- The consumer is at-least-once, while its PostgreSQL sink is effectively-once for the modeled payment effect through a unique idempotency key and a single DB transaction.
- A crash after DB commit but before offset commit causes a safe redelivery and a no-op duplicate.
- Region B retains remote-topic provenance (`A.<topic>`); application config must select that topic during recovery.
- Kafka RPO is determined by MM2 lag and the last replicated offsets, not by the producer's successful acknowledgment in Region A.
- The database holding idempotency state is itself critical DR data and must be protected by the database DR architecture.

## Not decided

- Cloud provider and managed-vs-self-managed Kafka service.
- Production broker count, replication factor, rack/zone placement, retention and throughput sizing.
- Active/active event ownership or multi-writer conflict resolution.
- Schema Registry, outbox/CDC, DLQ, retry topics and production security controls.

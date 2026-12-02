# ADR 0012: Kafka consumer crash-window recovery with an idempotent database sink

- Status: Accepted for the Phase 5 lab
- Date: 2026-11-29

## Context

The payment consumer writes a business effect to PostgreSQL and then commits the Kafka offset. Those two commits do not share a distributed transaction. A process can terminate after the PostgreSQL transaction is durable but before Kafka acknowledges the consumed record. Kafka will then redeliver the record because the group offset did not advance.

## Decision

Use at-least-once delivery with an idempotent PostgreSQL sink. The `processed_events` unique identity and `payment_effects` row are written in the same PostgreSQL transaction. The consumer commits the Kafka offset only after that transaction returns successfully. On redelivery, the unique idempotency identity causes a `DUPLICATE_NOOP`; the consumer then commits the Kafka offset.

Phase 5B verifies the exact crash window with a unique one-partition topic and group per run. The injected process exits abruptly with code 86 after the database commit and before the offset commit. The runner verifies no committed Kafka offset, one durable payment effect, a second delivery attempt after restart, a no-op duplicate outcome and the subsequent offset advance.

## Consequences

- A crash can cause a record to be delivered more than once; the consumer must be idempotent.
- The database idempotency key, payload fingerprint, delivery-attempt record and payment effect must commit atomically.
- The idempotency registry must be included in the same database durability/DR boundary as the payment effect. Losing the registry while retaining/replaying the event stream can cause repeated external effects.
- This is not end-to-end exactly-once processing and does not atomically commit PostgreSQL and Kafka.
- The local test uses one Kafka broker on one Docker host and a local PostgreSQL sink; it does not prove cross-region database recovery.

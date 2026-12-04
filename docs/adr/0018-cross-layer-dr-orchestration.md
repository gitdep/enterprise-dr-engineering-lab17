# ADR 0018: Human-gated cross-layer DR orchestration

- Status: Accepted for Local Lite lab
- Date: 2026-12-02

## Context

Phase 7 originally controlled only the NGINX HTTP Router. PostgreSQL Phase 2 and Kafka Phase 5 existed as independent Compose projects. A Router-only cutover could therefore send traffic to a region whose database writer, Kafka replication direction, consumer offsets, or DB sink were not ready.

## Decision

Introduce a cross-layer orchestrator with read-only PostgreSQL/Kafka/HTTP probes and an approval-gated HTTP commit.

The integrated consumer writes to the replicated PostgreSQL Phase 2 database through an optional Kafka tools runner attached to the PostgreSQL Compose network. The PostgreSQL `dr_kafka` schema is installed on the current writer and verified on the standby. A dedicated consumer group is included in MM2 checkpoints. The orchestrator checks PostgreSQL role/WAL/transaction state, Kafka brokers/MM2 direction, source/remote topic offsets, translated consumer group offsets, target HTTP health, and a recent integrated-consumer receipt.

PostgreSQL promotion and application write/consumer freezes remain explicit operator-controlled operations. MM2 direction changes are separately approved and guarded by source-freeze and old-consumer-stopped attestations. HTTP Router cutover is the final operation after the new data plane is verified. If the old source Kafka broker is unavailable, the promoted target may serve after its local Kafka→PostgreSQL probe passes; MM2 replication back to the old source is restored after source recovery.

## Consequences

- The workflow is a human-gated saga, not a distributed atomic transaction.
- A failed step requires operator inspection and a new plan; orchestration must not assume that previous side effects were rolled back.
- Retained-log length and consumer-offset gates are progress indicators, not record-by-record payload checksums. The one-record receipt is a separate end-to-end probe, not complete business-ledger reconciliation.
- The Kafka integrated path uses the actual PostgreSQL primary/standby pair, while the original Phase 5 standalone ledger database remains intact.
- The Router's region-web workload remains a static marker application. This lab proves control-plane ordering and DB/Kafka adapter connectivity, not a real production business API.
- Local Lite is still one host and does not prove independent-region failure, production fencing, or production RPO/RTO.

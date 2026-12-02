# ADR 0013: Controlled Kafka failback B→A

- **Status:** Accepted for the local engineering lab
- **Date:** 2026-11-29

## Context

Phase 5 initially establishes one-way A→B MirrorMaker 2 replication. During a DR event, Region B may become the active producer/consumer location while Region A is unavailable. Once A returns, simply turning A→B back on is unsafe: B may contain events created after the original A→B replication stopped, and consumer offsets belong to cluster/topic/partition coordinates that must be translated.

## Decision

Implement failback as a controlled, direction-exclusive workflow:

1. Confirm Region B writers are frozen/fenced outside the MM2 process.
2. Stop A→B MM2.
3. Enable B→A only, using `DefaultReplicationPolicy` and exact topic/group filters.
4. Replicate the B-origin stream into A under the `B.` remote-topic prefix.
5. Synchronize an inactive consumer group's translated offset and verify it at A.
6. Stop B→A MM2 before starting the same group at A, so periodic source-offset synchronization cannot overwrite A's newer progress with the old B offset.
7. Resume the group on A against the B-origin remote topic and reconcile the application database.
8. Enable A→B only, and verify a new A-origin generation reaches B.
9. Restore the default A→B config after successful verification. If a run fails after direction change, leave MM2 stopped for operator intervention.

The lab uses run-specific topics and does not rewrite B-origin records into an existing A-local topic. Stream consolidation or a new canonical topic generation is an application/data-migration decision and must be designed explicitly.

## Rationale

`DefaultReplicationPolicy` retains source-cluster provenance (`B.topic`, `A.topic`) and supports cycle detection. Running one direction at a time avoids treating MM2 as a global writer-election/fencing system. A unique inactive consumer group allows the lab to prove checkpoint/offset translation before the target-side consumer starts.

## Consequences

- Failback is an operator-controlled workflow, not automatic leader election.
- Remote topics are read-only replication outputs; producers write only to cluster-local topics.
- MM2 offset synchronization is asynchronous and must be observed/validated per topic-partition before cutover.
- The local confirmation gate is an operator assertion, not independent fencing. A production design needs out-of-band fencing/lease controls and independent regional infrastructure.
- Failed/interrupted direction changes leave MM2 stopped to avoid silently restarting the wrong replication flow.

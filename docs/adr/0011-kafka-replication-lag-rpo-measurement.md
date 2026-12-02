# ADR 0011: Measure Kafka replication RPO with a dedicated marked probe stream

- Status: Accepted for the local Phase 5A lab
- Date: 2026-11-29

## Context

MirrorMaker 2 is asynchronous. Producer acknowledgement in Region A does not imply that the same record is already durable in Region B. The lab needs a repeatable way to quantify the record gap at a simulated Region A loss point and how long MM2 takes to catch up after it returns.

## Decision

- Produce a continuous marked event stream to the dedicated Region A topic `dr.events.replication-probe`; replicate it to `A.dr.events.replication-probe` in B.
- Add a unique run ID and monotonically increasing sequence to each probe record. Use one stable message key per run so its sequence is ordered in one partition.
- Before stopping MM2, capture a frozen source high-watermark snapshot and require B to contain every sequence in that baseline with matching event identity. Because production continues during this gate, newer sequences already present in B are allowed; they are not treated as unexpected records. Exact source/target reconciliation is retained at the outage and final catch-up snapshots.
- Stop MM2 while production continues, stop and flush the probe producer, then take stable A/B snapshots while MM2 remains stopped.
- Count source sequences absent from B as potential data loss at that simulated failure point.
- Capture an explicit simulated Region A loss timestamp after producer flush and before the outage snapshots. Measure time-based RPO from the newest replicated probe event timestamp to that timestamp. For ad hoc comparisons without a failure timestamp, report target-event age at snapshot separately and leave RPO unset.
- Restart MM2 and measure time until every source sequence is present in B.
- Keep probe events out of the payment topic to avoid polluting ledger/payment tests.

## Consequences and limits

The exercise measures a local lab's observed replication behavior, not a production RPO guarantee. A meaningful time-based RPO requires synchronized clocks and a defined durable-acknowledgement boundary. This exercise uses one Docker host, one broker per cluster and plaintext networking; it does not simulate a real region/network partition. Region A remains available after the simulated failover point so the test can reconcile the source sequence set and demonstrate catch-up.

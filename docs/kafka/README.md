# Phase 5 – Kafka Multi-Region, event replay, offsets and idempotency

Phase 5 adds two independent Apache Kafka clusters and a one-way MirrorMaker 2 flow, plus a small payment-event producer/consumer. The consumer applies a durable PostgreSQL effect before synchronously committing the Kafka offset. The application-level unique idempotency key makes a redelivery after a crash safe.

## 1. Architecture and scope

```text
                     ACTIVE / PASSIVE (single writer)

    Region A                                               Region B
  +----------------+       MirrorMaker 2 (A -> B)       +----------------+
  | Kafka A        | =================================> | Kafka B        |
  | dr.events.     |          async replication         | A.dr.events.   |
  | payments       |                                    | payments       |
  +-------+--------+                                    +----------------+
          |                                                      ^
          | consumer                                             | DR consumer
          v                                                      |
  +----------------------+                            +----------+---------+
  | Payment consumer     |                            | Same application    |
  | auto commit = false  |                            | configured for B    |
  | DB first, offset 2nd |                            +--------------------+
  +----------+-----------+
             |
             v
  +----------------------+
  | PostgreSQL sink      |
  | processed_events     |
  | payment_effects      |
  | delivery_attempts    |
  +----------------------+
```

The Compose topology is a **local development model**, not two physically independent regions: both brokers, MirrorMaker and PostgreSQL run on one Docker host. Each Kafka cluster is a single KRaft broker/controller with replication factor 1. The actual cross-region design must use multiple brokers across independent availability zones, production replication factors, rack awareness, TLS/SASL, ACLs, private routing and independent failure domains.

The lab uses **active/passive** replication only. There is one intended producer authority in Region A. It does not enable A→B and B→A simultaneously. During DR activation, the operator must fence/disable Region A producers before enabling Region B writes. MM2 is asynchronous: a successful local producer acknowledgment does not mean the record has reached Region B. The last unreplicated records define the actual Kafka RPO at failure time.

## 2. Versions and topology

- Apache Kafka JVM image: `apache/kafka:4.4.0` (KRaft, no ZooKeeper).
- MirrorMaker 2: `connect-mirror-maker.sh` from the same Kafka 4.4.0 distribution.
- PostgreSQL sink: PostgreSQL 18.7.
- Python application: `confluent-kafka` client and Psycopg 3.

The Region A topic is `dr.events.payments`. With the default MirrorMaker 2 replication policy, the Region B remote topic is `A.dr.events.payments`; the source alias prefix preserves provenance and avoids accidentally collapsing records from different source clusters into the same topic name. This is the default behavior documented by Apache Kafka.

MirrorMaker 2 replicates topics and can translate consumer-group offsets using offset-sync and checkpoint metadata. The lab enables checkpoint emission and target offset synchronization. The target offset sync only writes when that group has no active consumers connected to the target cluster. Stop B-side consumers during checkpoint synchronization; do not assume that group offsets are globally shared or instantly consistent across clusters.

## 3. Start the lab

Requires Docker Engine, Docker Compose v2 and `make`:

```bash
cp deploy/kafka/.env.example deploy/kafka/.env
# Replace the local passwords in deploy/kafka/.env
make p5-up
make p5-status
make p5-init
```

Local endpoints:

- Region A: `localhost:19092`
- Region B: `localhost:29092`
- PostgreSQL sink: `localhost:15434`

Create payment events in Region A and process them:

```bash
make p5-write P5_COUNT=3
make p5-consume P5_MAX_MESSAGES=3 P5_IDLE_TIMEOUT_SEC=10
make p5-verify
```

Select a specific idempotency key to see how application-level identity is carried in the message:

```bash
make p5-write P5_IDEMPOTENCY_KEY=payment-intent-0001 P5_AMOUNT_MINOR=12500
```

The event key is the account ID to preserve per-account ordering within one partition. Do not choose a partition key that puts every payment into one partition; production key design must balance ordering needs with throughput and hot-key risk.

## 4. Producer idempotence is not business idempotency

Producer configuration explicitly sets:

- `enable.idempotence=true`
- `acks=all`
- retries enabled with a high delivery timeout
- `max.in.flight.requests.per.connection=5`

Kafka's idempotent producer protects a producer session from duplicates caused by internal retries. It does **not** deduplicate a new application-level send, an HTTP retry, a replayed payment event or a new producer session. The business operation is therefore deduplicated by `idempotency_key` in PostgreSQL, with `event_id` as the event identity and a SHA-256 payload fingerprint to detect key reuse with different contents.

The database transaction does the following atomically:

1. Record the delivery attempt.
2. Insert the unique processed-event identity (`event_id`, `idempotency_key`, payload hash).
3. Insert the durable payment effect only when that identity is new.

The consumer has `enable.auto.commit=false` and `enable.auto.offset.store=false`. It commits the PostgreSQL transaction first, then synchronously commits the Kafka record offset. This is at-least-once delivery with an idempotent sink, not a claim of exactly-once delivery across Kafka and PostgreSQL.

The `dr_app` database role is intentionally limited to `SELECT`/`INSERT` on the idempotency tables (plus sequence usage). The `processed_events` registry is append-only: the unique-index conflict coordinates duplicate inserts, then a plain `SELECT` verifies the stored fingerprint. Do not add `FOR UPDATE` to that lookup unless you also deliberately grant `UPDATE`; PostgreSQL requires `UPDATE` privilege for row-locking SELECT clauses.

### Crash-window exercise

`make p5-test` deliberately terminates after the first PostgreSQL commit but before the Kafka offset commit. On restart, Kafka redelivers that record. The database recognizes the same idempotency identity and does not apply a second payment effect. The expected evidence is three unique processed events/effects but at least four delivery attempts.

## 5. Consumer offsets and replay

Consumer offsets are per `(consumer group, topic, partition)`. A valid committed offset resumes consumption after a restart. A replay changes the committed group position; it is not a Kafka message mutation.

The replay helper defaults to **dry run**. Stop all consumers in that group before applying a reset:

```bash
# Preview a rewind to earliest in Region A
make p5-replay P5_REPLAY_MODE=earliest

# Apply only after every consumer in the group has stopped
make p5-replay P5_REPLAY_MODE=earliest P5_EXECUTE=1

# Or rewind by 100 offsets
make p5-replay P5_REPLAY_MODE=shift P5_SHIFT_BY=-100 P5_EXECUTE=1
```

After replay, the consumer may receive old events again. The database unique constraint protects the payment effect; it does not remove the cost of replaying records or guarantee safety if the business side effect happens outside the same DB transaction.

Region B replay topic:

```bash
P5_REGION=B make p5-status
P5_REGION=B make p5-consume P5_MAX_MESSAGES=10 P5_IDLE_TIMEOUT_SEC=10

# Only after an independent Region A producer fence and approved authority handoff:
make p5-write P5_REGION=B P5_CONFIRM_B_WRITES=YES P5_COUNT=1
```

The target topic is `A.dr.events.payments`. MM2's offset translation is based on offset-sync and checkpoint metadata; it is approximate at the replication boundary and can yield duplicates. The configured `offset.lag.max=1` trades extra metadata overhead for finer offset mapping in this low-volume lab. Production values require throughput, latency and duplicate-volume tests.

## 6. Inspect and operate

```bash
make p5-status
make p5-verify
make p5-down
```

MirrorMaker 2 logs and metrics should be monitored for connector/task health, record replication rate, record age/latency, checkpoint progress, source/target availability and failures. The official metric family is `kafka.connect.mirror`; export it into the production metrics stack rather than treating container logs as sufficient observability.

## 6A. Phase 5A – controlled replication lag and RPO measurement

This exercise creates a unique, marked stream on Region A, verifies a pre-fault replication baseline, deliberately stops MirrorMaker 2 while production continues, captures both clusters while MM2 is still down, then restarts MM2 and measures catch-up. It does not reset Kafka or PostgreSQL volumes.

Start the existing Phase 5 lab and ensure the source topic exists:

```bash
make p5-up
make p5-init
```

`p5-init` also creates the isolated `dr.events.replication-probe` topic. MM2's allow-list includes that topic and its remote counterpart is `A.dr.events.replication-probe`; Phase 5A does not inject synthetic test payments into the real `dr.events.payments` topic. The Phase 5A runner force-recreates the MM2 service to load the updated allow-list before it starts the probe.

Run the controlled test:

```bash
make p5a-lag-test \
  P5A_RATE_PER_SEC=5 \
  P5A_WARMUP_SEC=8 \
  P5A_OUTAGE_SEC=12 \
  P5A_CATCHUP_TIMEOUT_SEC=120
```

Defaults are 5 events/second, 8 seconds of warmup and a 12-second MM2 outage. The probe keeps publishing while MM2 is stopped, then flushes all acknowledged source writes before the source/target snapshots are taken. A stable run-specific account key keeps the probe events in one partition, so the sequence is ordered and easy to reconcile. Probe records use a dedicated topic, not the payment topic, so they cannot accidentally become ledger payment effects when a normal payment consumer resumes. A frozen baseline captured before stopping MM2 must appear in B first. Because the producer remains live during this gate, B is allowed to contain newer sequences beyond the frozen baseline; the gate verifies that every baseline event is present with the same event identity. The later outage snapshot and post-recovery check remain strict source/target set comparisons.

The report is written under `.dr-kafka/phase5a/` and includes:

- `source_count` / `target_count`: unique probe sequences visible in A and B at the simulated failure point.
- `events_not_replicated` and `missing_sequences`: source events not yet present in B. If A were permanently lost at that exact point, these are the probe events at risk.
- `source_to_target_event_timestamp_lag_seconds`: the difference between the newest source and newest replicated probe-event timestamps.
- `rpo_seconds_at_failure`: age of the newest replicated probe event at the explicitly recorded simulated Region A loss timestamp. The runner passes `--failure-at`; manual snapshot comparisons without that timestamp leave RPO unset.
- `latest_target_event_age_seconds_at_snapshot`: age of the newest replicated event at the time the target snapshot was captured. This is a diagnostic, not RPO; a delayed manual snapshot can show a large event age even when A and B contain exactly the same records.
- `catchup_seconds`: time from restarting MM2 until every source probe sequence is visible in B.
- `mm2_outage.actual_seconds`: measured duration from Compose confirming the MM2 stop to the restart command completing.

These are distinct measurements: event count lag is not a time-based RPO, and timestamp lag is not a Kafka offset difference. RPO is an observation at the explicitly timestamped simulated failure point, not a guarantee. Do not interpret `latest_target_event_age_seconds_at_snapshot` from a later manual comparison as outage RPO. The test uses one host clock; meaningful time-based RPO in production requires synchronized clocks (for example, monitored NTP/Chrony) and a defined commit/acknowledgment boundary. If producer delivery to A fails, the test aborts rather than treating an unacknowledged send as durable.

The exercise deliberately keeps Region A available so it can take the authoritative source snapshot. It simulates the point at which Region A is assumed lost by measuring the B-side recovery point while MM2 is stopped; it does not physically destroy Region A or prove regional isolation. Restarting MM2 afterward demonstrates backlog catch-up only when A survives and returns.

Do not run consumers against the probe topics while the test is measuring. Do not run `p5-reset` or `p5-test`; neither is required. The script restores MM2 on normal exit and uses an exit trap to attempt restart if the exercise is interrupted.

Example interpretation (illustrative only): with 5 events/sec and 12 seconds of replication outage, the expected backlog is approximately 60 events, but actual counts depend on scheduling, producer delivery, and stop timing. Use the recorded report, not the nominal rate × duration estimate, as the measured result.


## 6B. Phase 5B – consumer crash recovery between DB commit and offset commit

This exercise isolates the critical at-least-once crash window. It creates a unique one-partition topic, a unique consumer group and one payment event with a run-specific idempotency key. It does not reset Kafka or PostgreSQL volumes and does not use the payment topic or the Phase 5A probe topic.

Run it while the Phase 5 services are healthy:

```bash
make p5-up
make p5b-crash-recovery-test

# Optional deterministic run ID / payload controls
make p5b-crash-recovery-test \
  P5B_RUN_ID=manual-crash-window-001 \
  P5B_AMOUNT_MINOR=12500 \
  P5B_CURRENCY=VND \
  P5B_ACCOUNT_ID=crash-recovery-lab
```

The runner performs these checks in order:

1. Create a fresh one-partition Region A topic and confirm the run-specific idempotency key has no prior PostgreSQL rows.
2. Produce exactly one payment event and start a consumer with a fresh run-specific group ID.
3. The consumer commits the PostgreSQL transaction containing the delivery-attempt row, processed-event identity and payment effect.
4. Fault injection uses `os._exit(86)` immediately after the DB commit and before `consumer.commit(message=...)`. This deliberately bypasses `finally` and `Consumer.close()`, so it is an abrupt process exit rather than a graceful group leave.
5. The runner queries the Kafka committed offset and expects `OFFSET_INVALID` (`-1001`): no offset was committed. It also confirms one processed-event row, one payment-effect row and one delivery-attempt row already exist.
6. A replacement consumer starts with the exact same topic and group. Its session timeout is 6 seconds; it waits for Kafka to expire the crashed member and reassign the partition. It must receive the same record at offset 0, print `DUPLICATE_NOOP`, and synchronously commit offset 1.
7. PostgreSQL must still contain one processed event and one payment effect, while delivery attempts increase from one to two.

Expected evidence:

| Evidence | After injected crash | After redelivery |
|---|---:|---:|
| Kafka committed offset for partition 0 | `-1001` (none) | `1` (next offset) |
| `processed_events` for the run key | 1 | 1 |
| `payment_effects` for the run key | 1 | 1 |
| `consumer_delivery_attempts` for run key/group | 1 | 2 |
| Consumer outcome | `APPLIED` | `DUPLICATE_NOOP` |

The JSON report and both consumer logs are written to `.dr-kafka/phase5b/`. Every test uses a new topic and group so previous test records or offsets cannot contaminate the result. The topic is retained for inspection (seven-day retention); it may be deleted after the evidence is archived. A `P5B_RUN_ID` is single-use: re-running the same ID deliberately fails because the topic already exists. Generate a new ID for each independent test.

This validates **DB-first, at-least-once delivery with an idempotent PostgreSQL sink**. It does not make the DB transaction and Kafka offset commit atomic. It also does not prove that the idempotency registry survives a regional database failover: in production, the idempotency state and the payment effect must share the same durable transaction boundary and be protected by the database DR design.

## 6C. Phase 5C – controlled Kafka failback B→A

This exercise rehearses a deliberate return of Kafka producer/consumer authority from Region B to recovered Region A. It is deliberately **not** an always-on bidirectional MM2 topology. Exactly one MM2 direction is enabled at a time, and the default `DefaultReplicationPolicy` is retained so B-origin records arrive in A as `B.<topic>` and A-origin records arrive in B as `A.<topic>`. The source-prefix naming helps preserve provenance and MM2 cycle detection; remote topics are not application write targets. See the [Apache Kafka MirrorMaker 2 design](https://cwiki.apache.org/confluence/display/KAFKA/KIP-382%3A+MirrorMaker+2.0) for replication-policy and cycle-detection semantics.

**Operator safety gate:** before running, all uncontrolled Region B producers must be stopped/fenced by the operator. The script asks for `P5C_CONFIRM_B_FENCED=YES`, but this is an explicit operator attestation, not a real distributed fencing mechanism. The local Docker lab cannot fence a remote host, cloud identity, or network path. A production runbook must use independent infrastructure/network/identity controls and verify a single writer before changing replication direction.

Run the exercise while Kafka A, Kafka B and the PostgreSQL lab sink are healthy:

```bash
make p5-up
make p5c-controlled-failback-test P5C_CONFIRM_B_FENCED=YES

# Optional controls: six B-origin events, consume two at B, then four at A.
make p5c-controlled-failback-test \
  P5C_CONFIRM_B_FENCED=YES \
  P5C_RUN_ID=manual-failback-001 \
  P5C_EVENT_COUNT=6 \
  P5C_B_PREFIX_COUNT=2 \
  P5C_RETURN_EVENT_COUNT=2
```

The runner performs these steps:

1. Verify that both brokers and the PostgreSQL sink are healthy, require the explicit B-side write-fence acknowledgement, and acquire a local MM2-config lock.
2. Create a new one-partition, run-specific B-local topic `dr.events.failback.<run-id>` and produce a finite marked event batch. The synthetic producer exits after delivery; it is the only B writer used by this test.
3. Start a unique consumer group at B and process a prefix (default two records), committing the B source-topic offset. This creates a real source offset that must be translated during reverse replication.
4. Stop the existing A→B MM2 process and render a B→A-only configuration with an exact topic/group allow-list. The old direction is disabled before the reverse direction is enabled.
5. Mirror the B-origin topic to A as `B.dr.events.failback.<run-id>`, snapshot both sides and wait for strict sequence/event-ID reconciliation.
6. Wait for MM2 to synchronize the inactive B consumer group's translated offset into A. The test requires the A-side committed offset to equal the B prefix offset before starting any A consumer.
7. After the translated offset is verified, stop B→A MM2 **before** starting the A consumer. The B source group still has the old offset; leaving offset synchronization running could overwrite A's newer committed progress once the target group becomes inactive.
8. Start the same consumer group on A against the remote `B.` topic. It must process only the remaining suffix and finish at the full event count. PostgreSQL must show one processed event/payment effect/delivery attempt per event, with no prefix replay.
9. Enable A→B only, create a separate A-local return-generation topic, produce a small A-origin batch, and prove it arrives in B as `A.<return-topic>`.
10. On successful completion, restore the repository's default A→B configuration and restart MM2. If the exercise fails or is interrupted after a direction change, the runner restores the saved config but deliberately leaves MM2 stopped. Inspect the report/logs and choose the correct direction manually before restarting.

Evidence is saved under `.dr-kafka/phase5c/`: per-run report, B/A source and target snapshots, producer/consumer logs and the original MM2 properties file. Each run ID is single-use because the topic must be newly created; use a new ID for every rehearsal. The test does not delete Kafka/PostgreSQL volumes.

**Important topic/stream boundary:** B-origin events remain on the imported `B.dr.events.failback.<run-id>` topic in A. The lab deliberately does not rewrite/flatten those records into an existing A-local payment topic. An application can consume both the imported B stream and new A-local generation during a migration window, or an explicitly governed stream migration can republish/compact into a new canonical topic. Do not write to MM2 remote topics. The test's A return stream uses a separate topic generation so that origin and ordering remain auditable.

**Offset boundary:** the test verifies MM2's translated consumer offset for a one-partition test topic and a quiescent group. MM2 checkpoints/offset mappings are asynchronous and may be approximate; a real failback must stop consumers, allow checkpoint sync, verify per-partition offsets and accept/reconcile any replay boundary before cutover. Never assume raw offset numbers are identical across independently written topics.

**Production gaps:** this remains a single-host lab with one broker per region, RF=1, plaintext listeners and a shared local PostgreSQL sink. The write-freeze confirmation is not independent STONITH/fencing; no actual cloud region is disconnected. The exercise proves direction change, reverse data movement, translated group-offset handoff and a return replication stream, not production-grade global writer election or an automatic Kafka failback controller.


## 7. Failure and DR runbook boundaries

A safe Region B activation requires an external single-writer control procedure. This lab deliberately does not automate the authority handoff because Kafka cluster mirroring does not provide a cross-region lease or application writer fence.

1. Declare the Region A incident and determine whether Region A is unavailable or merely isolated.
2. Fence Region A producers and consumers using infrastructure/network/identity controls. Do not rely only on DNS or an application feature flag.
3. Estimate last replicated offsets per topic/partition and declare the accepted Kafka RPO.
4. Verify Region B topic availability, MM2 checkpoints and translated consumer-group offsets.
5. Start consumers against Region B and the remote topic `A.dr.events.payments` using the intended group ID.
6. Enable Region B-local producers only after the write-authority handoff is approved. New B-originated events should use B-local topic names; they are a separate event origin.
7. Reconcile payment intents and downstream side effects against the authoritative financial ledger before declaring recovery complete.

Do not point Region B consumers at `dr.events.payments` when the intended backlog is the replicated Region A stream; that is a distinct B-local topic. Do not run active consumers for the same recovery group on both clusters at once.

Failback is a separate controlled operation: restore Region A, establish a new replication direction after reviewing topic naming and offset ownership, validate lag and data completeness, fence writes in B, then move producer/consumer authority. Do not simply enable a reverse MM2 flow with the old flow still active and assume event order or exactly-once behavior.

## 8. Known lab limitations / production gaps

- One broker per cluster, one controller per cluster, one Docker host, plaintext listeners, no rack awareness, replication factor 1 and `min.insync.replicas=1`.
- One-way A→B MM2 flow, single MirrorMaker process and no independent regional MM2 workers.
- PostgreSQL sink is one local container, not a regionally protected database. Use Phase 4 as a separate database HA exercise; a production deployment needs the database DR architecture to protect the idempotency state together with the ledger.
- No Schema Registry, Avro/Protobuf compatibility gates, outbox/CDC, DLQ, bounded retry topic, consumer lag autoscaling, ACL/SASL/TLS, metrics exporter or quota enforcement yet.
- The app writes a sample payment effect to its PostgreSQL sink; it does not call a payment provider or move real money.
- Kafka transactions can provide atomic Kafka-to-Kafka processing when used with `read_committed`, but do not make an external PostgreSQL transaction and Kafka offset commit atomic without a carefully designed pattern. This lab uses DB-first + idempotent retry instead.

Run `make p5-test` on a Docker-enabled workstation. It deletes only the named Phase 5 Kafka and PostgreSQL volumes and must not be run against valuable local data.

## 9. Upstream references

- [Apache Kafka 4.4.0 downloads and Docker image](https://kafka.apache.org/community/downloads/)
- [Kafka 4.4 geo-replication and MirrorMaker 2](https://kafka.apache.org/44/operations/geo-replication-cross-cluster-data-mirroring/)
- [MirrorMaker 2 configuration](https://kafka.apache.org/44/configuration/mirrormaker-configs/)
- [Producer configuration and idempotence](https://kafka.apache.org/44/configuration/producer-configs/)
- [Consumer configuration](https://kafka.apache.org/44/configuration/consumer-configs/)
- [Broker group session-timeout limits](https://kafka.apache.org/44/configuration/broker-configs/)
- [Consumer group offset reset operations](https://kafka.apache.org/44/operations/basic-kafka-operations/)


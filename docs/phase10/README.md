# Phase 10 — Data Consistency & Recovery (Local Lab)

## Purpose

Phase 10 moves the DR lab from control-plane state and authority contracts to
verifiable data-plane recovery evidence. It deliberately reuses the existing
Phase 7.3 PostgreSQL A/B and Kafka A/B + MirrorMaker 2 topology. It does not
bootstrap a second unrelated data stack and does not mutate the current runtime
when running inspection, offset comparison, ledger reconciliation or reports.

## Scope

| Subphase | Local Lab deliverable |
|---|---|
| 10.1 | PostgreSQL system identifier, timeline, writer/standby role, WAL positions and receiver evidence |
| 10.2A | Online `pg_basebackup`, `pg_verifybackup`, isolated restore smoke and read-only data-level validation |
| 10.2B | Separate recovery profile seeded from the verified backup; WAL archiving and time-targeted PITR acceptance |
| 10.3 | Kafka A/B source/mirrored topic partition retained-log comparison for both payment and replication-probe topics |
| 10.4 | MM2 translated payment consumer-offset validation against source/target retained bounds and equal remaining lag; target group must be inactive |
| 10.5 | Read-only `dr_kafka` business-ledger reconciliation and A/B row digests |
| 10.6 | Cross-layer recovery-point report with explicit RPO evidence, not invented RPO seconds |
| 10.7 | Duplicate/conflict replay guard contract and deterministic data recovery exercises |

## Run order

Use Python 3.12 from the repository root. PostgreSQL and Kafka Compose stacks
must already be started using the existing project runbooks.

```bash
# Deterministic logic tests; no Docker services are contacted
python3.12 -m unittest discover -s tests -p 'test_phase10_*.py' -v
python3.12 -m compileall -q scripts/phase10 tests
python3.12 -m scripts.phase10.cli exercise

# Live, read-only evidence from the existing Phase 7.3 stacks
python3.12 -m scripts.phase10.cli inspect-postgres
python3.12 -m scripts.phase10.cli inspect-kafka --region both
python3.12 -m scripts.phase10.cli kafka-acceptance --group dr-p7x-integrated-ledger
python3.12 -m scripts.phase10.cli ledger-reconcile
python3.12 -m scripts.phase10.cli report --output .dr-phase10/reports/recovery-point.json

# Backup and isolated restore (explicit, creates local backup files and a
# disposable container with --network none; does not alter source volumes)
python3.12 -m scripts.phase10.cli backup
python3.12 -m scripts.phase10.cli restore-smoke --backup-dir .dr-phase10/backups/<run-id>/basebackup
python3.12 -m scripts.phase10.cli restore-validate --backup-dir .dr-phase10/backups/<run-id>/basebackup

# Determine whether the existing live Phase 7.3 A/B config supports PITR
python3.12 -m scripts.phase10.cli pitr-preflight

# Create a separate PITR clone from the verified Phase 10.2A backup
python3.12 -m scripts.phase10.cli pitr-profile-create \
  --backup-dir .dr-phase10/backups/<run-id>/basebackup
python3.12 -m scripts.phase10.cli pitr-profile-status

# Run the time-targeted PITR acceptance exercise
python3.12 -m scripts.phase10.cli pitr-acceptance

# Stop/start only the dedicated profile; the named volumes are retained
python3.12 -m scripts.phase10.cli pitr-profile-stop
python3.12 -m scripts.phase10.cli pitr-profile-start

# Final Phase 10 acceptance. Collects fresh PG/Kafka/ledger evidence, runs a
# deterministic replay-guard exercise and a fresh isolated data restore validation,
# then evaluates the latest saved PITR report. Run the 77+ unittest suite separately.
python3.12 -m scripts.phase10.cli full-acceptance \
  --backup-dir .dr-phase10/backups/<run-id>/basebackup
```

## Safety boundaries

- Inspection uses `psql` SELECTs and Kafka CLI metadata/offset queries only.
- Ledger reconciliation reads `dr_kafka.processed_events`, `payment_effects`,
  and `consumer_delivery_attempts`; it never updates or deletes business rows.
- Kafka checks inspect both `dr.events.payments` and `dr.events.replication-probe`
  on source and MM2 remote clusters. They compare per-partition retained log
  lengths (`latest - earliest`), not raw absolute offsets. Only the payment topic
  requires consumer-group offsets; the telemetry/probe topic does not.
- MM2 payment group translation is checked by verifying source and translated
  target commits fall inside each cluster's retained bounds and have equal
  remaining lag (`local latest - local committed offset`). Only partitions with
  a source committed offset require a target translation; empty/unconsumed
  partitions are not treated as missing commits. Numeric committed offsets are
  not required to be equal. The target group must be inactive so
  checkpoint synchronization can be treated as current. These checks are
  read-only; they do not reset offsets, produce messages, stop consumers or
  change MM2 direction.
- `backup` first verifies exactly one PostgreSQL primary and one standby with
  matching system identifiers. It uses `pg_basebackup --wal-method=stream` and
  `pg_verifybackup`; it does not stop or promote either database.
- `restore-smoke` and `restore-validate` start the backup in uniquely named,
  disposable containers with no network and remove only those containers. The
  source volumes are not mounted. `restore-validate` performs SELECT-only schema,
  idempotency-key, payment-effect linkage, and row-digest checks.
- `pitr-profile-create` copies an already verified backup into dedicated named
  Docker volumes and starts a separate PostgreSQL clone with `--network none`.
  It removes the copied `.pgpass` from that clone only after `pg_verifybackup`;
  the original backup is not modified. No Phase 7.3 container, network or volume
  is attached to this profile.
- The isolated clone enables `archive_mode=on` at startup and writes completed WAL
  and any timeline history files into its dedicated WAL archive volume using an
  atomic, idempotent archive helper. Its 15-second `archive_timeout` is a local
  exercise setting, not a production recommendation. A new `pg_basebackup` is taken from this
  clone. The PITR restore container mounts the WAL archive volume read-only and
  uses `recovery.signal`, `restore_command`, and `recovery_target_time`.
- `pitr-profile-stop` stops only the dedicated profile container. The profile's
  data and WAL archive volumes are deliberately retained. Do not use
  `docker volume prune` or `docker compose down -v` as a cleanup shortcut.
- SQL in `scripts/phase10/sql/001_replay_guard.sql` is opt-in and separate from
  the existing `dr_kafka` schema. Do not apply it to a live environment without
  first reviewing the principal grants and transaction integration.
- No Phase 10 command promotes or reseeds the live Phase 7.3 PostgreSQL A/B
  services, changes Kafka/MM2 direction, cuts over the HTTP Router, or changes
  a Phase 9 authority lease. The PITR exercise promotes only its disposable
  no-network restore container after the configured recovery target is reached.

## PITR limitation in the current lab

The existing PostgreSQL Compose configuration includes `wal_level=replica`,
streaming replication, and WAL retention settings, but its recorded command
configuration does not enable `archive_mode` and an `archive_command`. Therefore
`pitr-preflight` is expected to return BLOCKED on the current topology. A
successful base-backup restore smoke is not a time-targeted PITR test.

Phase 10.2B performs this exercise on a dedicated clone seeded from the
verified Phase 10.2A backup. The clone uses `archive_mode=on` and a separate
named WAL archive volume; the target restore uses an explicit UTC
`recovery_target_time`. Never change the running Phase 7.3 PostgreSQL startup
configuration as a side effect of Phase 10 inspection or PITR testing.

## Evidence interpretation

- PostgreSQL byte lag is not directly converted to RPO seconds.
- Kafka offset lag is reported in records per partition, not seconds.
- Retained-log length parity is a replication-progress indicator, not a
  record-by-record payload checksum. The integrated consumer receipt and
  PostgreSQL ledger reconciliation are separate complementary checks.
- `last_replay_at` is a timestamp observation, not proof of the most recent
  committed business event.
- `dr_kafka` row digests compare the complete local lab table rows in stable
  idempotency-key order. This is suitable for a small local dataset; production
  reconciliation should be chunked/partitioned (for example, Merkle-style)
  rather than materializing a single large `string_agg`.
- A recovery-point report is observational and never authorizes promotion or
  traffic cutover by itself.

## Replay guard contract

The in-memory `ReplayGuard` and opt-in PostgreSQL function classify events as:

- `APPLY`: previously unseen event and idempotency key.
- `DUPLICATE`: identical event ID, idempotency key and payload digest.
- `CONFLICT`: identity or payload mismatch; must be quarantined and alerted.

The PostgreSQL classifier must be called in the same database transaction as
the corresponding business effect. The opt-in SQL also provides a transactional
outbox contract with `FOR UPDATE SKIP LOCKED` batch claiming, leases and publish
receipts. Delivery is at-least-once; the consumer replay guard remains required.
The migration is not yet wired into the Phase 7.3 payment producer/consumer, and
the Local Lab uses the existing `dr_app` principal for the contract; production
must separate producer and publisher identities.

## Production gaps intentionally retained

- Current A/B PostgreSQL and Kafka topology is a single-host Local Lab, not
  independent Region failure domains.
- The Phase 7.3 live A/B PostgreSQL topology still has WAL archiving disabled;
  `pitr-preflight` is expected to remain BLOCKED there. Phase 10.2B proves the
  PITR mechanism on a separate clone seeded from the verified Phase 10.2A backup;
  it does not enable archiving on the live A/B services.
- Production backup retention/immutability, off-host copy, archive durability
  across independent failure domains, restore RTO measurements and production
  RPO guarantees are not yet accepted.
- No live Kafka event replay to an isolated production-grade sink is performed.
- The transactional outbox schema/functions are a validated SQL contract, not yet
  connected to the Phase 7 payment producer/CDC publishing loop.
- Kafka MM2 offset translation is validated against actual target retained
  bounds and remaining consumer lag; it does not prove business-event
  exactly-once semantics.
- No production RPO/RTO claim is made from this Local Lab phase.

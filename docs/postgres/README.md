# Phase 2 – PostgreSQL Native DR Lab

This phase adds real PostgreSQL physical streaming replication to the Phase 1 local simulator.

## What it demonstrates

- PostgreSQL 18.7 primary/standby using WAL streaming replication.
- Initial standby bootstrap with `pg_basebackup -R`, a physical replication slot, and `standby.signal`.
- Primary-side sender metrics from `pg_stat_replication`.
- Standby receive/replay positions using `pg_last_wal_receive_lsn()` and `pg_last_wal_replay_lsn()`.
- A pre-promotion WAL byte-gap gate.
- Lab-only abrupt primary stop and manual `pg_ctl promote`.
- New writes on the promoted DR Region.
- Re-seed of old Primary from the current writer using `pg_basebackup`.
- Reverse replication, final write freeze, old-writer stop/fence, promote back, and re-seed of the DR Region to restore A→B standby topology.
- An append-only double-entry transaction model with a deferred balance constraint.

## Architecture

```text
Initial state:
  Region A (pg-a, Primary)
       | physical WAL streaming, async
       v
  Region B (pg-b, Standby)

After failover:
  Region A (stopped/fenced)
  Region B (promoted Primary; accepts new writes)

Failback preparation:
  Region B (current Primary)
       | pg_basebackup + WAL streaming
       v
  Region A (re-seeded Standby)

Controlled cutover:
  Freeze application writes -> capture B flush LSN -> stop/fence B
  -> verify A replayed through the captured LSN -> promote A

Restore DR posture:
  Region A (new Primary)
       | pg_basebackup + WAL streaming
       v
  Region B (new Standby)
```

## Requirements

- Docker Engine and Docker Compose plugin.
- Linux, macOS, or Windows with a Docker-compatible shell.
- Approximately 2 GB RAM free for the two database containers is a practical starting point.

The current execution environment used to generate this repository did not have Docker installed, so the Compose lifecycle has not been run here. Shell syntax, YAML parsing, and Phase 1 tests are checked. The repository CI includes a Docker-enabled PostgreSQL integration job; also run `make pg-test` on your Docker host to validate your local Docker Desktop/runtime.

## Quick start

```bash
# From the repository root
make pg-up
make pg-status
make pg-lag  # detects the current primary/standby direction
```

The first run creates `deploy/postgres/.env` from `.env.example`. Change the local-only passwords before use. Never reuse them in another environment.

`make pg-up` is intentionally conservative. It starts both services only when the persisted volumes are empty (first boot) or show one primary plus one standby. After a promotion, both stopped volumes can appear to be primaries because the old primary was never demoted; in that ambiguous state the helper refuses to start both. Start only the verified current writer with `docker compose -f deploy/postgres/compose.yaml up -d pg-b` (or `pg-a`, according to the recorded authoritative writer), and do not start the stale former primary. This marker check is only a local-lab guard; production must use independent fencing and writer authority.

## Write and replicate

```bash
make pg-write PG_SERVICE=pg-a PG_FROM=alice PG_TO=merchant PG_AMOUNT_MINOR=12500 PG_IDEMPOTENCY_KEY=payment-intent-001
make pg-wait-catchup WAIT_SECONDS=60
make pg-validate PG_SERVICE=pg-a
make pg-validate PG_SERVICE=pg-b
```

`amount_minor` is an integer in the smallest currency unit. The key is unique. Repeating the same key must not create another transaction or another pair of ledger entries.

## Failover exercise

First ensure the standby has replayed the primary's current flush LSN:

```bash
make pg-wait-catchup WAIT_SECONDS=60
make pg-lag
CONFIRM_WRITE_FREEZE=YES make pg-failover PG_MAX_LAG_BYTES=0
make pg-status
```

The failover script requires an explicit application write-freeze acknowledgement, checks there are no open transactions, then measures the current primary flush LSN versus the standby replay LSN. It refuses to stop the primary if the observed byte gap exceeds `PG_MAX_LAG_BYTES`. The default is zero. If the gate passes, it sends SIGKILL to the local `pg-a` container (a lab-only hard-failure simulation) and promotes `pg-b`.

A zero observed byte gap at one sampling instant is **not** a production RPO=0 guarantee for asynchronous replication. It does not prove that every client-acknowledged transaction was synchronously durable at the standby. Use synchronous commit/quorum or an engine/managed-service guarantee appropriate to the business RPO.

Write to the promoted Region:

```bash
make pg-write PG_SERVICE=pg-b PG_FROM=alice PG_TO=merchant PG_AMOUNT_MINOR=25000 PG_IDEMPOTENCY_KEY=dr-payment-001
make pg-validate PG_SERVICE=pg-b
```

## Failback: B → A, then restore A → B standby posture

1. Ensure no application writes are sent to the old Region A. The script requires A's container to be stopped before it erases/re-seeds the A data volume.
2. Re-seed A from the current writer B with a fresh `pg_basebackup` and a new physical replication slot.
3. Start A as a standby of B and wait for it to replay through B's current flush LSN.
4. Freeze writes in the application layer. For this lab there is no application service, so the operator must explicitly acknowledge the freeze.
5. Capture B's final flush LSN and stop B, which fences the local old writer.
6. Verify A replayed through the captured final LSN. Only then promote A.
7. Re-seed B from A and start B as the new standby.
8. Confirm A is primary, B is in recovery, and data validation matches.

```bash
make pg-failback-prepare
make pg-lag  # now reports B -> A reverse replication
CONFIRM_WRITE_FREEZE=YES make pg-failback-cutover
make pg-reseed-b
make pg-status
make pg-lag
```

If A does not replay through B's final flush LSN, the script refuses to promote A. B is stopped at that point to preserve the final write boundary; follow the abort/recovery runbook before explicitly restarting the still-authoritative B. Keep A as standby and do not improvise a dual-writer arrangement.

## Tests

```bash
make pg-test
```

The integration test also disconnects/reconnects the local Compose network briefly to prove the WAL-gap gate blocks promotion. It is destructive to the two named local Docker volumes (`enterprise-dr-pg-lab-a` and `enterprise-dr-pg-lab-b`). It requires an explicit reset confirmation internally. Do not point it at any non-disposable database. `make pg-up` includes role-marker checks and refuses ambiguous two-primary/partial-running states; it deliberately does not auto-start a potentially stale old primary.

## Limitations – not production-ready

This is a single-host Docker lab, not a multi-region HA product. In particular:

- Docker network loss is not equivalent to an independent cloud-region failure.
- The script's `docker compose kill` is a local container stop, not external STONITH or cloud fencing. The role-aware `make pg-up` guard is a lab safety aid, not a production writer-election mechanism.
- The Compose topology uses asynchronous physical streaming replication.
- A pre-failover LSN measurement is not proof that all acknowledged commits are safe.
- A local Compose volume is not independent backup or cyber recovery.
- There is no quorum manager, distributed lease service, fencing token enforcement in the application, automatic failover, or managed failover orchestration.
- The lab has one standby, no multi-AZ topology, no TLS, no secrets manager, no archive/PITR backup service, and no production-grade monitoring/alerting.
- No application connection pool is present; connection draining/reconnect must be added in the application integration epic.

Use it to learn PostgreSQL mechanics and rehearse the sequence. A production implementation must be designed against the actual database engine, network failure model, quorum, durability contract, security boundary, backup design, and regulatory/business RTO/RPO.

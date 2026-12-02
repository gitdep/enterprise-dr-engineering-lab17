# Phase 3 — PostgreSQL Synchronous Replication, Quorum & Fencing

Phase 3 hardens the Phase 2 PostgreSQL physical-replication lab by adding a third PostgreSQL node and a quorum synchronous-replication policy.

> **Safety boundary:** This is a destructive, single-host Docker Compose lab. It demonstrates PostgreSQL WAL acknowledgement semantics, local failure exercises, a deliberately simple host-level fence, promotion checks, standby reconfiguration, `pg_rewind`, and failback. It is **not** a production HA manager, a distributed consensus system, multi-region fencing, or a substitute for Patroni/another tested orchestrator plus independent fencing. Never point these scripts at production data.

## 1. Learning objectives

By the end of this phase you should be able to:

1. Explain the difference between asynchronous, synchronous and quorum synchronous replication.
2. Configure `synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'` and verify `sync_state = 'quorum'`.
3. Demonstrate that one unavailable standby can be tolerated while another quorum candidate remains.
4. Demonstrate that application commits block/time out when no eligible synchronous standby is available and `synchronous_commit=on`.
5. Explain why PostgreSQL synchronous quorum is **not** leader election, a distributed lock, or STONITH.
6. Fence the old primary in the local lab, promote a selected standby, and reconfigure the remaining standby to follow the new timeline.
7. Use `pg_rewind` to rejoin the old primary as a standby, then perform a controlled reverse-direction failback.
8. Validate that ledger entries, idempotency keys and balances remain consistent throughout the exercise.

## 2. Topology

```text
Initial state

                       synchronous_standby_names
                       ANY 1 (pg_b, pg_c)

          ┌──────────────────────────────────────┐
          │                                      │
          v                                      v
   ┌──────────────┐                       ┌──────────────┐
   │ Region A     │                       │ Region B     │
   │ pg-a         │──── WAL stream ──────>│ pg-b         │
   │ PRIMARY      │                       │ STANDBY      │
   └──────┬───────┘                       └──────────────┘
          │
          │ WAL stream
          v
   ┌──────────────┐
   │ Region C     │
   │ pg-c         │
   │ STANDBY      │
   └──────────────┘

After failover (illustrative)

   pg-a = stopped/fenced
   pg-b = promoted primary
   pg-c = reconfigured standby following pg-b

After failback and topology restoration

   pg-a = primary
   pg-b = standby following pg-a
   pg-c = standby following pg-a
```

All three containers are on one Docker host and one bridge network. The names Region A/B/C are logical labels only; they are **not independent cloud Regions or failure domains**.

## 3. Why `ANY 1`?

The primary uses:

```conf
synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'
synchronous_commit = on
```

PostgreSQL calls `ANY num_sync (...)` quorum-based synchronous replication. Each commit using synchronous commit waits for replies from at least `num_sync` eligible standbys in the candidate list. Here, one of the two standbys must confirm the commit. PostgreSQL identifies eligible synchronous candidates in `pg_stat_replication` with `sync_state = 'quorum'`.

This lab's intended behavior:

| Available streaming candidates | Result for a write using `synchronous_commit=on` |
|---|---|
| pg-b and pg-c | Commit waits for one eligible standby acknowledgement |
| Only pg-b | Commits can proceed through pg-b |
| Only pg-c | Commits can proceed through pg-c |
| Neither | Commit waits; the lab test applies a statement timeout and verifies that the probe transaction did not persist |

**Important trade-off:** `ANY 1` is a one-standby acknowledgement policy. It tolerates loss of one standby while the other is connected, but it does not guarantee a durable copy on *both* standbys for every commit. A failure that removes the primary and the one standby that acknowledged a particular transaction before the other standby receives it can still create a data-loss scenario. If the business failure model requires every acknowledged commit to be present on both standbys, use `ANY 2 (pg_b, pg_c)` and accept that writes stop when either standby is unavailable. Choose `num_sync` from the business-approved failure model; do not choose it merely to make a test green.

`ANY` here is PostgreSQL's quorum selection for WAL acknowledgements. It does not implement a consensus-based leader election protocol and does not fence a former primary.

## 4. `synchronous_commit` semantics

| Setting | Wait condition | Use/consideration |
|---|---|---|
| `off` | Does not wait for WAL flush | Can lose recent commits after crash; not for critical ledger writes |
| `local` | Waits for local WAL flush only | Does not wait for remote standby |
| `remote_write` | Waits for remote OS write, not necessarily durable flush | Weaker durability than `on` |
| `on` | Waits for local flush and synchronous standby flush | Lab default for financial writes |
| `remote_apply` | Waits until synchronous standby replays the commit | Stronger visibility condition, higher latency; not automatically required for every payment write |

This lab sets the server default and the `dr_app` role default to `on`. A role default is a default, not an immutable policy: an application session/transaction can request a weaker mode if its privileges and application code allow it. Production must control connection/session settings, separate roles by durability class, review code paths, and monitor/validate the actual commit policy. Do not assume `ALTER ROLE ... SET` by itself prevents a client from overriding a user-settable setting.

Synchronous replication increases commit latency by at least the primary-to-standby acknowledgement round trip and can increase lock duration/contention. Benchmark it with realistic WAL volume, transaction size, network RTT and failure scenarios before production rollout.

## 5. Requirements

- Docker Engine and Docker Compose plugin.
- `make`, Bash, Python 3, and `jq` is not required.
- PostgreSQL 18.7 image is built locally from the repository Dockerfile.
- Allow the Docker bridge subnet `172.30.0.0/16` or change it in `compose.yaml` if it conflicts with an existing route.
- Recommended: at least 3–4 GB of available RAM for the three PostgreSQL containers and helper containers.

The local build environment used to author this phase did not include Docker or `psql`; therefore its Docker integration lifecycle has not been executed by the authoring environment. CI includes a Docker-enabled integration job. Run the lab locally and review the output before treating the phase as verified on your machine.

## 6. Quick start

From the repository root:

```bash
# Creates deploy/postgres-quorum/.env from .env.example on first run.
# Change the local-only credentials before use.
make pgq-up

make pgq-status
make pgq-lag
make pgq-wait-quorum PGQ_NODE=pg-a REQUIRED_STANDBYS=2 WAIT_SECONDS=120
```

The `pgq-up` command is deliberately fresh-volume-only. If named volumes already exist while all nodes are stopped, it refuses to start them automatically. This prevents a stopped former primary from being started blindly after promotion. Do not use `pgq-up` as a generic restart command.

For a disposable full lifecycle run, use:

```bash
make pgq-test
```

`pgq-test` calls the Phase 3 reset script itself, then bootstraps the three nodes and runs the destructive quorum/failover/failback test. It deletes only the Phase 3 named lab volumes and `.dr-pg-quorum` local evidence. Do not use it if you need to preserve the current Phase 3 data.

### Troubleshooting: `no pg_hba.conf entry ... 127.0.0.1 ... no encryption`

The application-role smoke test connects to TCP loopback (`-h 127.0.0.1`) from inside each PostgreSQL container. The Docker bridge rule for `172.30.0.0/16` does not match `127.0.0.1`, and a `hostssl` rule would not match a non-TLS loopback connection. The lab HBA file therefore includes this narrowly scoped local-lab rule:

```conf
host    all    dr_app    127.0.0.1/32    scram-sha-256
```

Use `host`, not `hostssl`, for this local-only TCP smoke test. This is not a production HBA policy; production should use TLS, narrow network ranges, managed credentials and an audited access policy.

If you edited `deploy/postgres-quorum/config/pg_hba.conf` while containers are already running, reload the HBA configuration on each running node without restarting the whole cluster:

```bash
for node in pg-a pg-b pg-c; do
  docker compose -f deploy/postgres-quorum/compose.yaml exec -T "$node" \
    psql -X -U dr_admin -d dr_lab -c "SELECT pg_reload_conf();"
done
```

Then verify the application login (adjust the password to the value in `deploy/postgres-quorum/.env`):

```bash
source deploy/postgres-quorum/.env
docker compose -f deploy/postgres-quorum/compose.yaml exec -T \
  -e "PGPASSWORD=$APP_PASSWORD" pg-a \
  psql -X -h 127.0.0.1 -U dr_app -d dr_lab \
  -c "SHOW synchronous_commit;"
```

If the earlier `make pgq-test` stopped at this HBA check, it did not reach the later failover steps. To rerun the complete disposable lifecycle after fixing HBA, run `make pgq-test` directly; it resets and recreates the Phase 3 lab. Do not run `make pgq-up` against the existing stopped volumes. If you need to preserve existing data, first inspect `make pgq-status`, `docker compose -f deploy/postgres-quorum/compose.yaml ps -a`, the node roles and timelines; do not reset or start all nodes blindly.

## 7. Observe synchronous replication

On the current primary:

```sql
SHOW synchronous_commit;
SHOW synchronous_standby_names;

SELECT application_name, state, sync_state,
       sent_lsn, write_lsn, flush_lsn, replay_lsn,
       write_lag, flush_lag, replay_lag
FROM pg_stat_replication
ORDER BY application_name;
```

On a standby:

```sql
SELECT pg_is_in_recovery(),
       pg_last_wal_receive_lsn(),
       pg_last_wal_replay_lsn();

SELECT status, sender_host, written_lsn, flushed_lsn,
       received_tli, latest_end_lsn
FROM pg_stat_wal_receiver;
```

From the shell:

```bash
make pgq-status
make pgq-lag
```

Interpret the columns carefully:

- `state='streaming'` means a streaming connection is active.
- `sync_state='quorum'` means the standby is in the candidate set for `ANY` quorum synchronous replication.
- `flush_lsn` is the sender's view of the standby's flushed WAL position; `replay_lsn` is the applied/replayed position.
- A low replay lag is not itself a proof of a particular transaction's business correctness. Use transaction IDs, watermarks and financial reconciliation as well.

## 8. Write a financial transaction

```bash
make pgq-write \
  PGQ_NODE=pg-a \
  PGQ_FROM=alice \
  PGQ_TO=merchant \
  PGQ_AMOUNT_MINOR=12500 \
  PGQ_IDEMPOTENCY_KEY=payment-phase3-001

make pgq-validate PGQ_NODE=pg-a
make pgq-wait-catchup PGQ_SOURCE=pg-a PGQ_TARGET=pg-b WAIT_SECONDS=60
make pgq-wait-catchup PGQ_SOURCE=pg-a PGQ_TARGET=pg-c WAIT_SECONDS=60
```

`amount_minor` is an integer in the smallest currency unit. Repeating an identical idempotency key/payload must not create additional ledger entries. Reusing the same key with a different payload must fail.

## 9. Exercise quorum availability

The automated test performs these steps:

1. Starts A as primary and B/C as streaming standbys.
2. Enables `ANY 1 (pg_b, pg_c)` on A.
3. Confirms both standbys show `sync_state='quorum'`.
4. Disconnects B from the Docker network and verifies a write succeeds through C.
5. Reconnects B and waits for it to catch up.
6. Disconnects both B and C and verifies an application commit blocks until the test's statement timeout; the probe row is absent after rollback.
7. Reconnects both standbys and verifies quorum recovery.

Run the full disposable lifecycle test:

```bash
make pgq-test
```

This test resets the Phase 3 named volumes. Do not use it on any environment containing data you want to keep.

## 10. Controlled failover: A → B

First, ensure both standbys are healthy and current:

```bash
make pgq-wait-quorum PGQ_NODE=pg-a REQUIRED_STANDBYS=2 WAIT_SECONDS=120
make pgq-wait-catchup PGQ_SOURCE=pg-a PGQ_TARGET=pg-b WAIT_SECONDS=120
make pgq-wait-catchup PGQ_SOURCE=pg-a PGQ_TARGET=pg-c WAIT_SECONDS=120
```

Write and validate a test transaction, then fence A while waiting for B to replay the final fence watermark:

```bash
CONFIRM_FENCE=YES \
FENCE_REASON="planned phase-3 lab failover" \
FENCE_PROMOTION_TARGET=pg-b \
make pgq-fence PGQ_NODE=pg-a
```

Promote B only after the fence evidence and replay gate pass:

```bash
make pgq-promote PGQ_TARGET=pg-b PGQ_FENCED=pg-a
```

At this point the application role remains `NOLOGIN`. Reconfigure C to follow the new B timeline, wait for one quorum standby, then enable application writes:

```bash
make pgq-rewire PGQ_TARGET=pg-c PGQ_SOURCE=pg-b PGQ_SLOT=region_c_from_b_slot
make pgq-wait-quorum PGQ_NODE=pg-b REQUIRED_STANDBYS=1 WAIT_SECONDS=120
make pgq-enable-writes PGQ_NODE=pg-b

make pgq-write PGQ_NODE=pg-b PGQ_IDEMPOTENCY_KEY=payment-after-failover-001
make pgq-validate PGQ_NODE=pg-b
```

The fence script writes local evidence under `.dr-pg-quorum/fences/`. That evidence is only a local Docker-host artifact; it is not independent proof acceptable for production.

## 11. Failback: B → A

The current writer is B. A must remain stopped until it is re-seeded/rewound from B. Do not start the old primary as a writer.

### 11.1 Rejoin old A as B's standby

```bash
make pgq-failback-prepare
make pgq-lag
```

This uses `pg_rewind` on A while A is stopped, then starts A as a standby following B. It waits until B sees A as a synchronous quorum candidate.

If `pg_rewind` fails, treat the target data directory as unusable. The lab includes an explicit destructive fresh-basebackup fallback, which is only permitted while the old target is stopped/fenced:

```bash
# Example: B is current primary; A is stopped
make pgq-reseed-old-primary PGQ_TARGET=pg-a PGQ_SOURCE=pg-b
```

This overwrites the stopped target's disposable lab volume, creates a new physical slot, runs `pg_basebackup`, applies the correct target quorum profile, starts it as a standby and waits for catch-up. Use this only for the disposable lab data.

### 11.2 Generate and replicate writes while B remains primary

```bash
make pgq-write PGQ_NODE=pg-b PGQ_IDEMPOTENCY_KEY=payment-before-failback-001
make pgq-wait-catchup PGQ_SOURCE=pg-b PGQ_TARGET=pg-a WAIT_SECONDS=120
```

### 11.3 Freeze writes, fence B and promote A

```bash
CONFIRM_FENCE=YES \
FENCE_REASON="planned phase-3 lab failback to A" \
FENCE_PROMOTION_TARGET=pg-a \
make pgq-fence PGQ_NODE=pg-b

make pgq-promote PGQ_TARGET=pg-a PGQ_FENCED=pg-b
```

### 11.4 Restore the original A → B/C quorum posture

```bash
make pgq-rewire PGQ_TARGET=pg-c PGQ_SOURCE=pg-a PGQ_SLOT=region_c_return_slot
make pgq-rewind-old-primary PGQ_TARGET=pg-b PGQ_SOURCE=pg-a
make pgq-wait-quorum PGQ_NODE=pg-a REQUIRED_STANDBYS=2 WAIT_SECONDS=180
make pgq-enable-writes PGQ_NODE=pg-a
make pgq-validate-topology
make pgq-status
make pgq-lag
```

Only declare the original DR posture restored after A is the sole primary, B/C are in recovery and streaming as quorum candidates, and the ledger validates on all nodes.

## 12. Why fencing is separate from synchronous quorum

PostgreSQL synchronous replication controls when a transaction commit is acknowledged relative to standby WAL replies. It does not:

- Elect exactly one new primary across a network partition.
- Power off or isolate a former primary.
- Prevent an old primary from accepting writes after a network partition heals.
- Maintain a global writer epoch enforced by every application and database write path.
- Decide which standby is authoritative after a multi-node failure.

The local lab's `fence-primary.sh` does two lab-only actions: it disables `dr_app` and terminates its sessions, then kills the local Docker container. The Docker host is the external control plane for this exercise. This is **not** production STONITH.

A production design needs a separately failure-tolerant HA authority/orchestrator (for example, Patroni with a properly designed DCS, or an equivalent platform), a documented quorum/leader policy, watchdog/STONITH or cloud/virtualization fencing where supported, and a data-plane mechanism that rejects stale writer epochs. The orchestrator must not promote based solely on the fact that a TCP connection to the old primary failed.

Also distinguish a planned fence from an unplanned region loss. In this lab the primary is still reachable long enough to freeze the application role and capture a final flush LSN. During a real abrupt region loss, that final watermark may be unavailable. The promotion decision must then use the HA manager's recorded synchronous membership, surviving replicas' durable WAL positions/timelines, the approved RPO policy, and the actual failure model. Never fabricate a final LSN or assume a stale standby contains every acknowledged write.

## 13. Production engineering considerations

Before adapting these mechanics to production:

- Choose `ANY num_sync` from the business failure model. `ANY 1` and `ANY 2` have materially different write availability and durability trade-offs.
- Keep standby nodes in independent failure domains; three containers on one laptop do not provide failure-domain independence.
- Benchmark RTT, commit latency, transaction lock duration, WAL throughput, checkpoint behavior and replica disk flush performance.
- Monitor replication slots and WAL retention. A stalled slot can fill `pg_wal`; set alert thresholds and an explicit invalidation/reseed procedure.
- Use TLS, narrow `pg_hba.conf` CIDRs, secret management, rotated credentials and separate least-privilege roles.
- Keep replication credentials separate from app credentials; don't run applications as database superusers.
- Ensure every financial write path uses the intended durability policy. A role default can be overridden at session/transaction level if the role is allowed to set it.
- Consider `synchronous_commit=remote_apply` only where standby read visibility is required; it is more expensive than waiting for WAL flush.
- Include external payment state inquiry, callbacks, idempotency and settlement reconciliation in application recovery.
- For logical replication failover slots, review PostgreSQL 18 `sync_replication_slots` and `synchronized_standby_slots`; this lab uses physical replication and does not implement logical slot failover.
- `pg_rewind` requires `wal_log_hints=on` or data checksums and `full_page_writes=on`; the Phase 3 init script persists these settings in `postgresql.conf` instead of relying only on container command-line flags. The target must be stopped. PostgreSQL can perform crash recovery for an uncleanly stopped target by default, but the target is still treated as offline during the operation. Required WAL from the divergence point must be available. If rewind fails or required WAL is missing, take a fresh base backup rather than restarting a questionable target.
- PostgreSQL replication and `pg_rewind` docs: https://www.postgresql.org/docs/18/runtime-config-replication.html, https://www.postgresql.org/docs/18/warm-standby.html, https://www.postgresql.org/docs/18/app-pgrewind.html.

## 14. Known lab limitations

- Single Docker host and single Docker network; not real region/AZ failure domains.
- No Patroni/DCS, distributed leader election or independent STONITH.
- Local host `SIGKILL` is used as an exercise fence.
- No TLS, production secrets manager, KMS/HSM or cloud identity integration.
- No WAL archive/PITR service; WAL retention is bounded for the exercise.
- No production connection pool, service mesh, DNS automation or application fleet.
- No actual payment-provider integration.
- No production capacity/performance benchmark.
- Docker integration has to be run on a Docker-enabled host or CI runner.

## 15. Evidence to capture

For each exercise, preserve:

- Start/end UTC times and operator/approver identities.
- `SHOW synchronous_commit` and `SHOW synchronous_standby_names`.
- `pg_stat_replication` before/after each failure.
- `pg_stat_wal_receiver` on standbys.
- Fence evidence and reason.
- Promotion target and replay watermark.
- Timeline IDs (`pg_control_checkpoint()`/timeline history as appropriate for the chosen version/tooling).
- Ledger transaction count, debit/credit totals and account balances.
- Actual outage, commit-block and recovery durations.
- Any RPO exception and its explicit risk/business approval.
- Failback replication and final topology validation.

The lab should produce evidence that supports a post-exercise report; a green process exit alone is not enough.

## Troubleshooting: SQL file not found inside a container

The quorum Compose file bind-mounts repository SQL files into each PostgreSQL
container at `/opt/dr-lab/sql`. Scripts that invoke `psql` through
`docker compose exec` must therefore use the **container path**, not the host
checkout path such as `/Users/<user>/.../deploy/postgres/sql/...`.

The Phase 3 helpers use `QSQL_DIR=/opt/dr-lab/sql` for this reason. If `psql`
reports that `write-transfer.sql` or `ledger-validation.sql` is missing, check:

```bash
docker compose -f deploy/postgres-quorum/compose.yaml \
  exec -T pg-a ls -l /opt/dr-lab/sql/
```

Expected files include `write-transfer.sql` and `ledger-validation.sql`.


## Troubleshooting: resume after fence succeeded but promotion failed

If the test exits after `FENCE VERIFIED` with `lib.sh: service: unbound variable`, update `scripts/postgres-quorum/lib.sh` from the v0.3.3 patch. The bug was a Bash `set -u` issue caused by referencing a variable in another assignment within the same `local` statement.

The current disposable lab is then in a partial failover state: old primary `pg-a` is stopped/fenced, while `pg-b` and `pg-c` remain standbys. **Do not rerun `make pgq-test`, `make pgq-reset`, or `make pgq-up` to resume this state.** After verifying the fence evidence and node roles, resume at:

```bash
make pgq-promote PGQ_TARGET=pg-b PGQ_FENCED=pg-a
make pgq-rewire PGQ_TARGET=pg-c PGQ_SOURCE=pg-b PGQ_SLOT=region_c_from_b_slot
make pgq-wait-quorum PGQ_NODE=pg-b REQUIRED_STANDBYS=1 WAIT_SECONDS=120
make pgq-enable-writes PGQ_NODE=pg-b
```

See `05-resume-after-partial-failover.md` for the full continuation through failback.

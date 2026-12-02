# Fencing, Promotion and Writer Authority

## Three independent controls

1. **Durability acknowledgement:** PostgreSQL sync replication controls which WAL copies must acknowledge a commit.
2. **Leader/writer authority:** An HA manager decides which node is allowed to be the leader under its quorum/lease rules.
3. **Fencing:** The old writer is prevented from accepting writes after authority transfers.

These are separate controls. `synchronous_standby_names='ANY 1 (...)'` is not a distributed consensus service and does not power off or fence a former primary.

## Lab fence behavior

`scripts/postgres-quorum/fence-primary.sh`:

1. Checks that the target is the current primary and at least one quorum candidate is streaming.
2. Disables `LOGIN` for the lab application role (`dr_app`) with synchronous commit enabled.
3. Terminates existing `dr_app` sessions and checks for active app transactions.
4. Captures the primary's final flush LSN.
5. Optionally waits for the designated promotion target to replay through that LSN.
6. Sends `SIGKILL` to the local Docker container and verifies it is stopped.
7. Writes a local JSON evidence record.

This is useful for deterministic local exercises only. It relies on one Docker host being able to kill the old container. It does not prove external STONITH, a distributed lease, or cloud control-plane independence.

## Production fencing patterns

The design must select and test controls appropriate to its environment, for example:

- HA orchestration with a consensus-backed DCS and a bounded leader lease.
- Cloud/provider API or hypervisor/storage fencing that proves the old instance is stopped or isolated.
- Watchdog-backed self-fencing when the node loses authority, where supported and validated.
- Database/application writer epochs that are checked on every write path, including background workers and privileged service paths.
- Network/storage isolation as an additional control, not the only control if stale processes may still write to shared storage.

A production process must explicitly define what constitutes proof of fencing. A failed health check or unreachable TCP port is not, by itself, proof that a primary cannot still write.

## Promotion checks in this lab

`promote.sh` requires:

- A local fence record for the previous primary.
- The target node is still in recovery.
- If a target was named in the fence record, the promotion target matches it.
- The target's received and replayed WAL have reached the captured final flush LSN.
- No other available standby has a later received WAL position.
- The target can be promoted and is confirmed to be primary.
- `dr_app` is verified `NOLOGIN` on the promoted primary until a quorum standby is re-established and writes are explicitly enabled.

The planned lab sequence can capture a final LSN because the old primary is still reachable during the controlled freeze. An abrupt region outage may not permit this. In that case a production HA manager must use its recorded sync membership, durable WAL positions, timeline history and approved RPO policy to choose a safe survivor. Do not invent a missing final watermark.

## Post-promotion sequence

1. Keep application writes disabled.
2. Reconfigure at least one surviving standby to follow the new timeline (`recovery_target_timeline='latest'`).
3. Confirm it is streaming and is a synchronous candidate.
4. Validate ledger state and outstanding external payment states.
5. Explicitly enable the application role / service traffic.

The application should not resume merely because `pg_is_in_recovery()` returns false.

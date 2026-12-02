# Resume after partial Phase 3 failover

This note applies only to the disposable local Docker lab. It is not a production DR runbook.

## Failure signature

The test successfully writes local fence evidence and stops `pg-a`, then exits with:

```text
scripts/postgres-quorum/lib.sh: line 92: service: unbound variable
```

Cause: Bash expands right-hand sides in a `local` statement before applying assignments. With `set -u`, this is unsafe:

```bash
local service="$1" record="${FENCE_DIR}/${service}.json" current_container
```

The fixed implementation assigns dependent variables on separate lines.

## Preserve the in-progress lab

Do **not** run `make pgq-test`, `make pgq-reset`, or `make pgq-up` to resume this state. `pgq-test` is destructive and resets the Phase 3 volumes; `pgq-up` intentionally refuses persisted volumes.

After updating `scripts/postgres-quorum/lib.sh`, verify that `pg-a` is stopped, `pg-b` and `pg-c` are running standbys, and the fence record for `pg-a` exists. The record must match the stopped container ID.

## Resume at promotion

```bash
make pgq-promote PGQ_TARGET=pg-b PGQ_FENCED=pg-a
make pgq-rewire PGQ_TARGET=pg-c PGQ_SOURCE=pg-b PGQ_SLOT=region_c_from_b_slot
make pgq-wait-quorum PGQ_NODE=pg-b REQUIRED_STANDBYS=1 WAIT_SECONDS=120
make pgq-enable-writes PGQ_NODE=pg-b
```

Then continue the lifecycle manually from the next test steps:

```bash
make pgq-write PGQ_NODE=pg-b PGQ_AMOUNT_MINOR=13000 PGQ_IDEMPOTENCY_KEY=phase3-dr-primary-001
make pgq-wait-catchup PGQ_SOURCE=pg-b PGQ_TARGET=pg-c WAIT_SECONDS=120
make pgq-failback-prepare
make pgq-write PGQ_NODE=pg-b PGQ_AMOUNT_MINOR=14000 PGQ_IDEMPOTENCY_KEY=phase3-before-failback-001
make pgq-wait-catchup PGQ_SOURCE=pg-b PGQ_TARGET=pg-a WAIT_SECONDS=120
CONFIRM_FENCE=YES FENCE_REASON='phase3 failback to Region A' FENCE_PROMOTION_TARGET=pg-a make pgq-fence PGQ_NODE=pg-b
make pgq-promote PGQ_TARGET=pg-a PGQ_FENCED=pg-b
make pgq-rewire PGQ_TARGET=pg-c PGQ_SOURCE=pg-a PGQ_SLOT=region_c_return_slot
make pgq-rewind-old-primary PGQ_TARGET=pg-b PGQ_SOURCE=pg-a
make pgq-wait-quorum PGQ_NODE=pg-a REQUIRED_STANDBYS=2 WAIT_SECONDS=120
make pgq-enable-writes PGQ_NODE=pg-a
make pgq-validate-topology
```

The exact commands assume the lifecycle stopped immediately after fencing A and before promoting B, as shown in the user-provided log. Before each step, inspect `make pgq-status`, `make pgq-lag`, and the relevant fence evidence. If node roles differ from the expected state, stop and reassess; do not execute the sequence blindly.

`make pgq-test` remains the clean-room full lifecycle test and should only be rerun after preserving any evidence you need and explicitly accepting that the Phase 3 volumes will be deleted.

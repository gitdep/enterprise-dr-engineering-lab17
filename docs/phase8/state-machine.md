# Phase 8.1 State Model

## Workflow lifecycle

```text
CREATED -> ASSESSING -> PREPARED -> RUNNING
                                      |
                                      +-> WAITING_APPROVAL -> RUNNING
                                      |
                                      +-> OBSERVING -> COMPLETED

Active state --pre-side-effect failure--> BLOCKED -> ASSESSING
Active state --unsafe/uncertain outcome--> RECOVERY_REQUIRED -> RESUME_BLOCKED
Pre-side-effect workflow ----------------> ABORTED
```

`BLOCKED` can be re-assessed only while the execution stage is `IDLE`, `ASSESSING`, or `PREPARED`. Once execution has entered `WRITES_FROZEN`, a new assessment is not a safe substitute for reconciliation.

`ABORTED`, `COMPLETED`, and `RESUME_BLOCKED` are terminal in Phase 8.1. Later phases may add explicit, evidence-gated recovery commands; they must not silently reopen these workflows.

## Execution stages

```text
IDLE
  -> ASSESSING
  -> PREPARED
  -> WRITES_FROZEN
  -> SOURCE_FENCED
  -> DB_PROMOTED
  -> KAFKA_SWITCHED
  -> CONSUMER_VERIFIED
  -> DATA_PLANE_READY
  -> TRAFFIC_COMMITTED  [operator approval required]
  -> OBSERVING
  -> COMPLETED
```

Only one forward stage may be advanced at a time. Stage skipping and backward transitions are rejected.

## Individual action lifecycle

```text
PENDING -> EXECUTING -> SUCCEEDED
                     -> FAILED
                     -> OUTCOME_UNKNOWN -> RECONCILING
                                             -> SUCCEEDED
                                             -> FAILED
                                             -> RECOVERY_REQUIRED
```

A missing acknowledgement is not evidence that an action failed. An `OUTCOME_UNKNOWN` action must be reconciled against observed runtime state before its workflow proceeds. Failed-action retry policy is deferred to Phase 8.5.

## Concurrency semantics

Every in-memory transition increments `version`. Callers may provide `expected_version`; a mismatch raises `ConcurrencyError`. This is a model-level guard only. Phase 8.2 must enforce the same check atomically in the durable store.

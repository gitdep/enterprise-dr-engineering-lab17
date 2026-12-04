# Phase 8.4–8.7 — Durable Recovery, Idempotency, Compensation & Exercises

## Phase 8.4 — Resume after shutdown/restart

`RecoveryManager` reopens the Phase 8.2 SQLite store, discovers action IDs from
its append-only journal, and loads current action snapshots. Any persisted
`EXECUTING` action is changed to `OUTCOME_UNKNOWN` before reconciliation. The
manager never reissues an infrastructure operation. It accepts an injected
observation provider and applies only fresh, verified terminal outcomes from
Phase 8.3 reconciliation. Missing, stale, contradictory, or partial evidence
keeps resume blocked.

The restart test closes/reopens the store in-process to model a new controller
process. It does not power-cycle the Mac or prove physical power-loss behavior.

## Phase 8.5 — Idempotent orchestration

`IdempotentActionCoordinator.admit` returns the existing action for an exact
idempotency-key replay and rejects a key bound to a different action identity.
Retries reuse the same durable action ID and idempotency key. A retry is denied
unless a verified append-only event proves `side_effects_applied=false`; it is
also bounded by `max_attempts`. The retry state transition is available at the
domain layer, but the coordinator is the policy gate. No infrastructure
executor is included in this local phase.

## Phase 8.6 — Abort, rollback & compensation

Abort is allowed only before `WRITES_FROZEN`. After that boundary, the workflow
enters `RECOVERY_REQUIRED`; the planner produces an explicit operator review
plan and never runs a compensating command. Evidence that one action had no
side effects does not prove that the overall data plane can be rolled back.
The current writer and traffic state must be preserved until a separately
validated recovery procedure is approved.

## Phase 8.7 — Automated DR exercise

The Phase 8.7 test suite covers controller restart while an action is
executing, unknown outcome fail-closed behavior, SQLite integrity, stale
observation, conflicting PostgreSQL writer evidence, Kafka direction mismatch,
Router mismatch after commit, and durable event journal reload. Additional
unit tests cover duplicate command replay, retry proof requirements,
pre-side-effect abort, and post-side-effect recovery. The CLI exercise command
currently executes the controller-restart and SQLite-integrity scenarios.

## Explicit limits

- No PostgreSQL promotion, Kafka/MM2 switch, Kubernetes mutation, or Router cutover is executed.
- No real distributed lock or multi-controller exclusion is implemented; SQLite is single-host.
- No real external fencing/STONITH proof is established.
- Local process-restart tests are not equivalent to host power-loss tests.
- A passing suite is not production acceptance or proof of regional independence.

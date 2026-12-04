# Phase 8 — Durable DR Control Plane & Recovery State Machine

## Scope of Phase 8.1

Phase 8.1 introduces the pure local workflow state machine. It models:

- Workflow lifecycle (`CREATED` through `COMPLETED` and safe-stop states).
- Execution stage progression (assessment, data-plane preparation, traffic commit, observation).
- Operator approval before traffic commit.
- Individual action lifecycle, including `OUTCOME_UNKNOWN` and reconciliation.
- In-memory optimistic version checks.

This phase does **not** persist workflow state, execute infrastructure commands, or claim host-crash recovery. Those are later Phase 8 capabilities.

## Relationship to existing code

- `src/dr_lab/*` remains the Phase 1 deterministic ledger/lifecycle simulator.
- `scripts/phase7/*` remains the Phase 7 local infrastructure controller and cross-layer adapters.
- `scripts/phase8/*` models the orchestration workflow around those components.
- `.dr-phase7/` is not modified by Phase 8.1.

The Phase 1 simulator's control file is not the Phase 8 workflow store and is not writer authority for the Phase 7 PostgreSQL/Kafka runtime.

## Run

Use Python 3.12 because the project declares `requires-python = ">=3.11"`:

```bash
python3.12 -m unittest discover -s tests -p 'test_phase8_*.py' -v
python3.12 -m scripts.phase8.cli demo
```

The demo is in-memory only. It does not contact Docker, PostgreSQL, Kafka, Kubernetes, Argo CD, or the HTTP Router.

## Phase 8.1 limitations

- No durable store or action journal yet.
- No cross-process/distributed lock.
- No real operator authentication or authorization.
- Approval is represented as a domain decision only.
- No retry execution policy; failed actions are terminal in this phase.
- `OUTCOME_UNKNOWN` must enter reconciliation and cannot be retried directly.
- Abort is permitted only before the first execution side-effect stage (`WRITES_FROZEN`).

## Phase 8.4–8.7

- `recovery.py`: restart recovery; converts stale `EXECUTING` actions to
  `OUTCOME_UNKNOWN`, then requires Phase 8.3 evidence before recording outcomes.
- `idempotency.py`: durable duplicate-command admission and evidence-gated,
  bounded retry of the same action identity.
- `compensation.py`: pre-side-effect abort and post-side-effect recovery plan;
  no automatic reverse promotion or traffic rollback.
- `exercise.py`: deterministic controller restart and SQLite integrity exercise.

Run the local exercise harness with:

```bash
python3.12 -m scripts.phase8.cli exercise
# Optional persistent evidence DB:
python3.12 -m scripts.phase8.cli exercise --db .dr-phase8/exercise.db
```

The exercise command does not mutate PostgreSQL, Kafka, Kubernetes, Docker, or
HTTP Router. It validates controller state behavior only.

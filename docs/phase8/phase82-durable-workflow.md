# Phase 8.2 — Durable Workflow State & Action Journal

## Scope

Phase 8.2 adds a local SQLite persistence adapter for the immutable Phase 8.1
`Workflow` and `Action` models. It stores workflow checkpoints, action state,
and an append-only, per-workflow event journal.

This phase does not execute PostgreSQL promotion, Kafka/MM2 changes, traffic
cutover, distributed leader election, or recovery reconciliation. Those remain
later Phase 8 capabilities. A persisted `SUCCEEDED` status is a controller
record, not independent proof that an infrastructure side effect occurred.

## Storage layout

The default local database location is `.dr-phase8/workflow.db`. The store
creates the parent directory when initialized. SQLite uses WAL mode and
`synchronous=FULL`; foreign keys are enabled on every connection. The database
is independent of the Phase 1 simulator ledger and `.dr-phase7/` evidence.

Tables:

- `workflows`: current immutable workflow snapshot and optimistic version.
- `workflow_actions`: current action snapshot and unique idempotency key.
- `workflow_events`: append-only journal with monotonically increasing sequence
  numbers within each workflow.

Workflow/action row changes and their corresponding journal event are written
inside one `BEGIN IMMEDIATE` transaction. A journal failure rolls back the
state update. Updates use a version compare-and-swap predicate.

## API

`DurableWorkflowStore(database)` initializes or opens the schema.

- `create_workflow(workflow)` / `load_workflow(workflow_id)`
- `save_workflow(updated, expected_version=..., event_type=..., payload=...)`
- `create_action(action)` / `load_action(action_id)`
- `find_action_by_idempotency_key(key)`
- `save_action(updated, expected_version=..., event_type=..., payload=...)`
- `list_events(workflow_id, after_sequence=...)`
- `integrity_check()`

Call the Phase 8.1 pure transition functions first, then persist the returned
model with the version that was read. The store verifies the version increment
and identity invariants; Phase 8.1 remains the owner of allowed transition rules.
A duplicate idempotency key is rejected, and callers can retrieve the existing
action by key instead of creating another one.

## Validation

From the repository root, using Python 3.12:

```bash
python3.12 -m unittest discover -s tests -p 'test_phase8_*.py' -v
python3.12 -m compileall -q scripts/phase8 tests/test_phase8_persistence.py
```

## Local Lab limitations

SQLite WAL is suitable here for a single-host local workflow store and process
restart exercises. It is not a multi-host HA database or distributed lock
service. `synchronous=FULL` improves local commit durability but does not protect
against disk loss, filesystem failure, or destruction of the laptop. Production
Transformation must replace this profile with a highly available control-plane
store and independent recovery/failure domains.

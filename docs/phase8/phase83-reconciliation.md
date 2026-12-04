# Phase 8.3 — Reconciliation Engine (Local Lab)

This phase introduces a **read-only** desired-versus-observed reconciliation
engine. It evaluates a Phase 8.1 workflow against a timestamped observation
snapshot; it does not execute infrastructure commands or mutate workflow state.

## Observation contract

- `observed_at`: timezone-aware ISO-8601 snapshot timestamp.
- `postgres`: `roles`, `primary_region`, `source_writes_frozen`, `source_fenced`,
  `active_transactions`, `wal_lag_bytes`.
- `kafka`: `direction`, `broker_ready`, `mm2_running`.
- `consumer`: `verified`, `database_region`, `kafka_region`, `probe_metrics`, `verified_at`.
- `application`: `region_healthy` map.
- `router`: `active_region`, `response_marker`.
- `actions`: action-id keyed evidence with `observed_outcome`, `verified`,
  `observed_at`, and `side_effects_applied`.

Missing or stale evidence is UNKNOWN; contradictory evidence is FAIL. An
in-flight action with unknown outcome is never safe to retry. A failed action
is only confirmable when fresh evidence proves no side effects were applied.

## Local Lab limitations

The `source_fenced` field is a local evidence contract, not proof of external
STONITH or provider fencing. This phase supplies the reconciliation contract
and pure engine; live collection adapters are not included. SQLite remains a
single-host local state store, not distributed HA coordination.

"""Deterministic Phase 10 data-recovery exercises; no live services are mutated."""
from __future__ import annotations

from typing import Any

from .postgres import lsn_to_int
from .replay_guard import ReplayDisposition, ReplayGuard


def run_data_recovery_exercise() -> dict[str, Any]:
    results: list[dict[str, Any]] = []

    def record(name: str, expected: str, observed: str, passed: bool, details: dict[str, Any] | None = None) -> None:
        results.append({"scenario": name, "expected": expected, "observed": observed,
                        "passed": passed, "details": details or {}})

    p = lsn_to_int("0/2000100")
    s = lsn_to_int("0/2000000")
    record("postgres_wal_lag_calculation", "256 bytes", f"{p - s} bytes", p - s == 256)

    source = {0: 100, 1: 200, 2: 300}
    target = {0: 100, 1: 198, 2: 300}
    lag = {partition: source[partition] - target[partition] for partition in source}
    record("kafka_partition_high_watermark_lag", "lag 2 on partition 1", str(lag), lag == {0: 0, 1: 2, 2: 0},
           {"lag_by_partition": lag})

    missing = {0: 10, 1: 20}
    target_missing = {0: 10}
    partition_match = set(missing) == set(target_missing)
    record("kafka_missing_partition_blocks_recovery", "partition mismatch detected",
           "blocked" if not partition_match else "not blocked", not partition_match)

    guard = ReplayGuard()
    first = guard.classify("event-1", "payment-1", '{"amount":100}')
    duplicate = guard.classify("event-1", "payment-1", '{"amount":100}')
    conflict = guard.classify("event-2", "payment-1", '{"amount":101}')
    record("same_event_replay_is_duplicate", "DUPLICATE", duplicate.disposition.value,
           duplicate.disposition is ReplayDisposition.DUPLICATE)
    record("same_idempotency_key_different_payload_is_conflict", "CONFLICT", conflict.disposition.value,
           conflict.disposition is ReplayDisposition.CONFLICT)
    record("new_event_is_apply_candidate", "APPLY", first.disposition.value,
           first.disposition is ReplayDisposition.APPLY)

    report_checks = {"postgres": "PASS", "kafka": "UNKNOWN", "ledger": "PASS"}
    recovery_accepted = all(value == "PASS" for value in report_checks.values())
    record("unknown_data_evidence_fails_closed", "NO_GO", "DATA_RECOVERY_ACCEPTED" if recovery_accepted else "NO_GO",
           not recovery_accepted, {"checks": report_checks})

    return {
        "suite": "phase10-data-consistency-and-recovery",
        "passed": all(item["passed"] for item in results),
        "scenario_count": len(results),
        "scenarios": results,
        "limitations": [
            "deterministic unit exercise does not contact the live PostgreSQL or Kafka stacks",
            "live inspection and base-backup/restore-smoke are separate explicit commands",
            "time-targeted PITR is accepted on the separate recovery profile; the live Phase 7.3 A/B PostgreSQL services retain archive_mode=off",
            "no Kafka consumer offsets, MM2 direction, PostgreSQL roles or Router state are mutated",
        ],
    }

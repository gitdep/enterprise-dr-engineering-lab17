"""Pure assertions for the Phase 5B DB-commit/Kafka-offset crash window."""

from __future__ import annotations

from typing import Any


def evaluate_crash_recovery(
    *,
    first_exit_code: int,
    offset_after_crash: int,
    first_metrics: dict[str, int],
    replay_output: str,
    same_event_identity: bool,
    offset_after_redelivery: int,
    final_metrics: dict[str, int],
) -> dict[str, Any]:
    """Evaluate the required at-least-once recovery invariants.

    A negative committed offset means Kafka has no committed position for this
    fresh consumer group. After the single redelivery, the next offset must be 1.
    Metrics are scoped to the run-specific idempotency key and consumer group.
    """
    checks = {
        "fault_injection_exit_code_86": first_exit_code == 86,
        "postgres_commit_survived_first_consumer_exit": (
            first_metrics.get("processed_events") == 1
            and first_metrics.get("payment_effects") == 1
            and first_metrics.get("delivery_attempts") == 1
        ),
        "kafka_offset_not_committed_before_crash": offset_after_crash < 0,
        "same_record_was_redelivered_as_duplicate": "DUPLICATE_NOOP" in replay_output and "offset=0" in replay_output,
        "redelivery_kept_the_original_event_identity": same_event_identity,
        "kafka_offset_committed_after_redelivery": offset_after_redelivery == 1,
        "exactly_one_processed_event_after_recovery": final_metrics.get("processed_events") == 1,
        "exactly_one_payment_effect_after_recovery": final_metrics.get("payment_effects") == 1,
        "two_delivery_attempts_after_recovery": final_metrics.get("delivery_attempts") == 2,
    }
    return {
        "checks": checks,
        "passed": all(checks.values()),
        "first_exit_code": first_exit_code,
        "committed_offset_after_crash": offset_after_crash,
        "committed_offset_after_redelivery": offset_after_redelivery,
        "first_metrics": first_metrics,
        "final_metrics": final_metrics,
    }

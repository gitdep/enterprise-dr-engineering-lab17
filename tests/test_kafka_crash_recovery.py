from __future__ import annotations

import unittest

from deploy.kafka.app.crash_recovery import evaluate_crash_recovery


class KafkaCrashRecoveryTests(unittest.TestCase):
    def _evaluate(self, **overrides):
        values = {
            "first_exit_code": 86,
            "offset_after_crash": -1001,
            "first_metrics": {
                "processed_events": 1,
                "payment_effects": 1,
                "delivery_attempts": 1,
            },
            "replay_output": "DUPLICATE_NOOP topic=... offset=0",
            "same_event_identity": True,
            "offset_after_redelivery": 1,
            "final_metrics": {
                "processed_events": 1,
                "payment_effects": 1,
                "delivery_attempts": 2,
            },
        }
        values.update(overrides)
        return evaluate_crash_recovery(**values)

    def test_passes_when_db_commit_precedes_crash_and_redelivery_is_deduplicated(self):
        result = self._evaluate()
        self.assertTrue(result["passed"], result["checks"])
        self.assertTrue(all(result["checks"].values()))

    def test_fails_if_kafka_offset_was_committed_before_crash(self):
        result = self._evaluate(offset_after_crash=1)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["kafka_offset_not_committed_before_crash"])

    def test_fails_if_redelivery_creates_a_second_payment_effect(self):
        result = self._evaluate(
            final_metrics={
                "processed_events": 2,
                "payment_effects": 2,
                "delivery_attempts": 2,
            }
        )
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["exactly_one_payment_effect_after_recovery"])

    def test_fails_if_record_is_not_observed_as_redelivered_duplicate(self):
        result = self._evaluate(replay_output="Consumer stopped: delivered=0 applied=0 duplicate_noop=0")
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["same_record_was_redelivered_as_duplicate"])

    def test_fails_if_redelivery_uses_a_different_event_identity(self):
        result = self._evaluate(same_event_identity=False)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["redelivery_kept_the_original_event_identity"])

    def test_fails_if_first_db_commit_did_not_survive_crash(self):
        result = self._evaluate(
            first_metrics={
                "processed_events": 0,
                "payment_effects": 0,
                "delivery_attempts": 0,
            }
        )
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["postgres_commit_survived_first_consumer_exit"])


if __name__ == "__main__":
    unittest.main()

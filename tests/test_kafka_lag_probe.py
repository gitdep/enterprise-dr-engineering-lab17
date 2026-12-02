from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path

from deploy.kafka.app.lag_probe import baseline_replication_status, compare_snapshots, parse_timestamp, validate_run_id


class KafkaLagProbeTests(unittest.TestCase):
    def _snapshot(self, topic: str, records: list[dict]):
        return {"run_id": "p5a-test-001", "topic": topic, "records": records}

    @staticmethod
    def _record(sequence: int, occurred_at: str):
        return {
            "sequence": sequence,
            "event_id": f"event-{sequence}",
            "occurred_at": occurred_at,
            "partition": 2,
            "offset": sequence,
        }

    def test_reports_missing_sequences_and_potential_loss_count(self):
        source = self._snapshot(
            "dr.events.payments",
            [self._record(0, "2026-11-29T00:00:00Z"), self._record(1, "2026-11-29T00:00:01Z"), self._record(2, "2026-11-29T00:00:02Z")],
        )
        target = self._snapshot("A.dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])

        report = compare_snapshots(source, target, as_of=datetime(2026, 11, 29, 0, 0, 5, tzinfo=timezone.utc))

        self.assertEqual(report["events_not_replicated"], 2)
        self.assertEqual(report["missing_sequences"], [1, 2])
        self.assertEqual(report["potential_data_loss_events_on_permanent_source_loss"], 2)
        self.assertEqual(report["rpo_seconds_at_failure"], 5.0)
        self.assertEqual(report["source_to_target_event_timestamp_lag_seconds"], 2.0)
        self.assertFalse(report["is_caught_up"])

    def test_reports_zero_event_gap_when_target_contains_all_source_events(self):
        records = [self._record(0, "2026-11-29T00:00:00Z"), self._record(1, "2026-11-29T00:00:01Z")]
        source = self._snapshot("dr.events.payments", records)
        target = self._snapshot("A.dr.events.payments", records)

        report = compare_snapshots(source, target)

        self.assertEqual(report["events_not_replicated"], 0)
        self.assertEqual(report["missing_sequences"], [])
        self.assertTrue(report["is_caught_up"])

    def test_reports_unexpected_target_sequence_as_an_anomaly(self):
        source = self._snapshot("dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target = self._snapshot(
            "A.dr.events.payments",
            [self._record(0, "2026-11-29T00:00:00Z"), self._record(9, "2026-11-29T00:00:09Z")],
        )

        report = compare_snapshots(source, target)

        self.assertEqual(report["unexpected_target_sequences"], [9])
        self.assertFalse(report["is_caught_up"])

    def test_measures_rpo_from_probe_start_when_no_target_records(self):
        source = self._snapshot("dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target = self._snapshot("A.dr.events.payments", [])

        report = compare_snapshots(
            source,
            target,
            as_of=datetime(2026, 11, 29, 0, 0, 5, tzinfo=timezone.utc),
        )

        self.assertEqual(report["events_not_replicated"], 1)
        self.assertEqual(report["rpo_seconds_at_failure"], 5.0)
        self.assertEqual(report["rpo_reference"], "probe_start_no_replicated_probe_event")
        self.assertFalse(report["is_caught_up"])


    def test_baseline_gate_allows_newer_target_sequences_while_source_is_live(self):
        source = self._snapshot(
            "dr.events.replication-probe",
            [self._record(0, "2026-11-29T00:00:00Z"), self._record(1, "2026-11-29T00:00:01Z")],
        )
        target = self._snapshot(
            "A.dr.events.replication-probe",
            [
                self._record(0, "2026-11-29T00:00:00Z"),
                self._record(1, "2026-11-29T00:00:01Z"),
                self._record(2, "2026-11-29T00:00:02Z"),
                self._record(3, "2026-11-29T00:00:03Z"),
            ],
        )

        report = baseline_replication_status(source, target)

        self.assertTrue(report["is_baseline_replicated"])
        self.assertEqual(report["source_baseline_count"], 2)
        self.assertEqual(report["target_visible_count"], 4)
        self.assertEqual(report["target_sequences_beyond_baseline"], [2, 3])

    def test_baseline_gate_rejects_missing_or_mismatched_source_events(self):
        source = self._snapshot(
            "dr.events.replication-probe",
            [self._record(0, "2026-11-29T00:00:00Z"), self._record(1, "2026-11-29T00:00:01Z")],
        )
        target_records = [
            self._record(0, "2026-11-29T00:00:00Z"),
            {**self._record(1, "2026-11-29T00:00:01Z"), "event_id": "wrong-event"},
        ]
        target = self._snapshot("A.dr.events.replication-probe", target_records)

        report = baseline_replication_status(source, target)

        self.assertFalse(report["is_baseline_replicated"])
        self.assertEqual(report["baseline_mismatched_sequences"], [1])

    def test_reports_snapshot_event_age_without_mislabeling_it_as_rpo(self):
        source = self._snapshot("dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target = self._snapshot("A.dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target["captured_at"] = "2026-11-29T01:30:00Z"

        report = compare_snapshots(source, target)

        self.assertIsNone(report["rpo_seconds_at_failure"])
        self.assertIsNone(report["failure_at"])
        self.assertEqual(report["latest_target_event_age_seconds_at_snapshot"], 5400.0)

    def test_reports_rpo_only_from_an_explicit_failure_timestamp(self):
        source = self._snapshot("dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target = self._snapshot("A.dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target["captured_at"] = "2026-11-29T01:30:00Z"

        report = compare_snapshots(
            source, target, as_of=datetime(2026, 11, 29, 0, 0, 5, tzinfo=timezone.utc)
        )

        self.assertEqual(report["rpo_seconds_at_failure"], 5.0)
        self.assertEqual(report["latest_target_event_age_seconds_at_snapshot"], 5400.0)
        self.assertEqual(report["failure_at"], "2026-11-29T00:00:05.000Z")

    def test_requires_timezone_aware_event_timestamps(self):
        with self.assertRaises(ValueError):
            parse_timestamp("2026-11-29T00:00:00")

    def test_rejects_naive_as_of_timestamp(self):
        source = self._snapshot("dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target = self._snapshot("A.dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        with self.assertRaises(ValueError):
            compare_snapshots(source, target, as_of=datetime(2026, 11, 29, 0, 0, 5))

    def test_rejects_mismatched_run_ids(self):
        source = self._snapshot("dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")])
        target = dict(self._snapshot("A.dr.events.payments", [self._record(0, "2026-11-29T00:00:00Z")]))
        target["run_id"] = "p5a-other"
        with self.assertRaises(ValueError):
            compare_snapshots(source, target)

    def test_phase5a_runner_uses_a_dedicated_topic_and_does_not_reset_volumes(self):
        root = Path(__file__).resolve().parents[1]
        runner = (root / "scripts/kafka/replication-lag-test.sh").read_text(encoding="utf-8")
        initializer = (root / "scripts/kafka/init-topics.sh").read_text(encoding="utf-8")
        mm2_config = (root / "deploy/kafka/config/mm2.properties").read_text(encoding="utf-8")

        self.assertIn("dr.events.replication-probe", runner)
        self.assertIn("--allow-target-ahead", runner)
        self.assertIn("--failure-at \"$failure_at\"", runner)
        self.assertIn("dr.events.replication-probe", initializer)
        self.assertIn(r"replication-probe)", mm2_config)
        self.assertNotIn("down -v", runner)
        self.assertNotIn("p5_compose down", runner)

    def test_rejects_unsafe_run_ids(self):
        for invalid in ("", "../escape", "contains spaces", "x" * 65):
            with self.subTest(run_id=invalid), self.assertRaises(ValueError):
                validate_run_id(invalid)


if __name__ == "__main__":
    unittest.main()

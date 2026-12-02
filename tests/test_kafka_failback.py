from __future__ import annotations

import unittest
from pathlib import Path

from deploy.kafka.app.event_contract import make_payment_event, mark_probe_event, payload_sha256
from deploy.kafka.app.failback import build_failback_report, render_mm2_config


ROOT = Path(__file__).resolve().parents[1]


class KafkaControlledFailbackTests(unittest.TestCase):
    def setUp(self):
        self.base = (ROOT / "deploy/kafka/config/mm2.properties").read_text(encoding="utf-8")

    def test_reverse_config_enables_only_b_to_a_with_exact_topic_and_group(self):
        rendered = render_mm2_config(
            self.base,
            direction="B_TO_A",
            topic="dr.events.failback.run_001",
            group_id="dr-failback-run_001",
        )
        self.assertIn("A->B.enabled = false", rendered)
        self.assertIn("B->A.enabled = true", rendered)
        self.assertIn(r"B->A.topics = ^dr\\.events\\.failback\\.run_001$", rendered)
        self.assertIn("B->A.groups = ^dr-failback-run_001$", rendered)
        self.assertIn("B->A.sync.group.offsets.enabled = true", rendered)
        self.assertIn("B->A.emit.checkpoints.enabled = true", rendered)
        self.assertIn("org.apache.kafka.connect.mirror.DefaultReplicationPolicy", rendered)

    def test_return_config_enables_only_a_to_b_and_preserves_original_allowlist(self):
        rendered = render_mm2_config(
            self.base,
            direction="A_TO_B",
            topic="dr.events.failback-return.run_001",
            group_id="dr-failback-run_001",
            forward_topic_pattern=r"dr\\.events\\.(payments|replication-probe)",
        )
        self.assertIn("A->B.enabled = true", rendered)
        self.assertIn("B->A.enabled = false", rendered)
        self.assertIn("payments|replication-probe", rendered)
        self.assertIn(r"dr\\.events\\.failback-return\\.run_001", rendered)

    def test_rejects_unsupported_direction_and_unsafe_topic(self):
        with self.assertRaises(ValueError):
            render_mm2_config(self.base, direction="BOTH", topic="topic", group_id="group")
        with self.assertRaises(ValueError):
            render_mm2_config(self.base, direction="B_TO_A", topic="../bad", group_id="group")

    def test_probe_metadata_does_not_change_business_payload_fingerprint(self):
        event = make_payment_event(
            event_id="4d8c9c5b-12d1-4b2c-bbb5-0cf4e7c488ed",
            idempotency_key="p5c-key-1",
            account_id="p5c-run-001",
            amount_minor=12500,
            currency="VND",
        )
        marked = mark_probe_event(event, "run_001", 7)
        self.assertEqual(marked["dr_probe_run_id"], "run_001")
        self.assertEqual(marked["dr_probe_seq"], 7)
        self.assertEqual(payload_sha256(event), payload_sha256(marked))

    def test_report_passes_only_when_offsets_data_and_db_are_reconciled(self):
        source_records = [
            {"sequence": i, "event_id": f"event-{i}", "occurred_at": f"2026-11-29T00:00:0{i}Z"}
            for i in range(3)
        ]
        target_records = [dict(record) for record in source_records]
        snapshot_a = {"run_id": "run-001", "records": source_records}
        snapshot_b = {"run_id": "run-001", "records": target_records}
        report = build_failback_report(
            run_id="run-001",
            source_topic="dr.events.failback.run-001",
            remote_topic="B.dr.events.failback.run-001",
            group_id="dr-failback-run-001",
            event_count=3,
            b_prefix_count=1,
            b_offset=1,
            a_offset_before_takeover=1,
            a_offset_after_takeover=3,
            source_snapshot=snapshot_a,
            target_snapshot=snapshot_b,
            db_metrics={"processed_events": 3, "payment_effects": 3, "delivery_attempts": 3},
            return_source_topic="dr.events.failback-return.run-001",
            return_remote_topic="A.dr.events.failback-return.run-001",
            return_source_count=2,
            return_target_count=2,
            checks={"operator_confirmed_uncontrolled_b_writers_fenced": True, "reverse_mm2_stopped_before_a_consumer_takeover": True},
        )
        self.assertTrue(report["passed"], report["checks"])
        self.assertTrue(all(report["checks"].values()))

    def test_report_fails_when_target_has_missing_event_or_bad_translated_offset(self):
        source = {"run_id": "run-001", "records": [
            {"sequence": 0, "event_id": "event-0", "occurred_at": "2026-11-29T00:00:00Z"},
            {"sequence": 1, "event_id": "event-1", "occurred_at": "2026-11-29T00:00:01Z"},
        ]}
        target = {"run_id": "run-001", "records": [source["records"][0]]}
        report = build_failback_report(
            run_id="run-001", source_topic="source", remote_topic="remote", group_id="group",
            event_count=2, b_prefix_count=1, b_offset=1, a_offset_before_takeover=0,
            a_offset_after_takeover=2, source_snapshot=source, target_snapshot=target,
            db_metrics={"processed_events": 2, "payment_effects": 2, "delivery_attempts": 2},
            return_source_topic="return", return_remote_topic="A.return",
            return_source_count=1, return_target_count=1,
            checks={"operator_confirmed_uncontrolled_b_writers_fenced": True, "reverse_mm2_stopped_before_a_consumer_takeover": True},
        )
        self.assertFalse(report["passed"])
        self.assertFalse(report["checks"]["reverse_topic_contains_all_b_origin_events"])
        self.assertFalse(report["checks"]["a_offset_was_translated_before_consumer_takeover"])

    def test_runner_requires_operator_fence_and_leaves_mm2_stopped_on_failure(self):
        runner = (ROOT / "scripts/kafka/controlled-failback-test.sh").read_text(encoding="utf-8")
        self.assertIn('P5C_CONFIRM_B_FENCED:-NO', runner)
        self.assertIn('P5C_CONFIRM_B_FENCED=YES', runner)
        self.assertIn('p5_compose stop mm2', runner)
        self.assertIn('MM2 is intentionally left STOPPED', runner)
        self.assertLess(runner.index('p5_compose stop mm2', runner.index('Verified translated A group offset')), runner.index('# 6. A resumes the same group'))
        self.assertNotIn('down -v', runner)
        self.assertNotIn('docker volume rm', runner)


if __name__ == "__main__":
    unittest.main()

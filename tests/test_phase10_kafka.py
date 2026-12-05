from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.phase10.kafka import KafkaLabAdapter


class FakeRunner:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def run(self, argv, *, timeout=30):
        argv = list(argv)
        self.calls.append(argv)
        return self.handler(argv)


class KafkaEvidenceTests(unittest.TestCase):
    def test_parse_partition_offsets(self):
        parsed = KafkaLabAdapter.parse_partition_offsets(
            "dr.events.payments:0:100\ndr.events.payments:1:200\nnoise"
        )
        self.assertEqual(parsed, {0: 100, 1: 200})

    def test_parse_consumer_group_offsets(self):
        raw = """GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID
""" + "dr-p7x-integrated-ledger dr.events.payments 0 50 60 10 consumer-x /127.0.0.1 client-x\n"
        parsed = KafkaLabAdapter.parse_consumer_group_offsets(raw)
        self.assertEqual(parsed[("dr.events.payments", 0)].current_offset, 50)
        self.assertEqual(parsed[("dr.events.payments", 0)].lag, 10)

    def test_parse_group_ignores_uncommitted_offsets(self):
        raw = "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID\ng t 0 - 20 - - - -"
        self.assertEqual(KafkaLabAdapter.parse_consumer_group_offsets(raw), {})

    def test_invalid_offset_time_is_rejected(self):
        adapter = KafkaLabAdapter(runner=FakeRunner(lambda _: ""), root=Path("/repo"))
        with self.assertRaises(ValueError):
            adapter.topic_offsets("A", "topic", time=0)

    def test_mm2_direction_requires_exactly_one_enabled_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "deploy/kafka/config").mkdir(parents=True)
            (root / "deploy/kafka/config/mm2.properties").write_text(
                "A->B.enabled=true\nB->A.enabled=false\n", encoding="utf-8"
            )
            adapter = KafkaLabAdapter(runner=FakeRunner(lambda _: ""), root=root)
            self.assertEqual(adapter.mm2_direction(), "A_TO_B")
            (root / "deploy/kafka/config/mm2.properties").write_text(
                "A->B.enabled=true\nB->A.enabled=true\n", encoding="utf-8"
            )
            self.assertIsNone(adapter.mm2_direction())

    def test_compare_replication_computes_partition_lag(self):
        def handler(argv):
            if "kafka-a" in argv and "--topic" in argv:
                return "dr.events.payments:0:100\ndr.events.payments:1:200"
            if "kafka-b" in argv and "--topic" in argv:
                return "A.dr.events.payments:0:100\nA.dr.events.payments:1:198"
            raise AssertionError(argv)
        adapter = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo"))
        report = adapter.compare_replication("A", "B")
        self.assertEqual(report.status, "PASS")
        self.assertEqual(report.lag_by_partition, {0: 0, 1: 2})

    def test_compare_replication_blocks_partition_set_mismatch(self):
        def handler(argv):
            if any("kafka-a" in item for item in argv):
                return "dr.events.payments:0:100\ndr.events.payments:1:200"
            return "A.dr.events.payments:0:100"
        adapter = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo"))
        report = adapter.compare_replication("A", "B")
        self.assertEqual(report.status, "BLOCKED")
        self.assertTrue(any("partition sets differ" in x for x in report.blockers))

    def test_compare_replication_blocks_target_ahead(self):
        def handler(argv):
            return "dr.events.payments:0:100" if "kafka-a" in argv else "A.dr.events.payments:0:110"
        adapter = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo"))
        report = adapter.compare_replication("A", "B")
        self.assertEqual(report.status, "BLOCKED")

    def test_consumer_offsets_must_fit_target_retention_bounds(self):
        def handler(argv):
            if any("kafka-a" in item for item in argv) and any("kafka-consumer-groups.sh" in item for item in argv):
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 50 60 10"
            if any("kafka-b" in item for item in argv) and any("kafka-consumer-groups.sh" in item for item in argv):
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 40 50 10"
            if "--time" in argv and "-2" in argv:
                return "A.dr.events.payments:0:10" if any("kafka-b" in item for item in argv) else "dr.events.payments:0:0"
            return "A.dr.events.payments:0:100" if any("kafka-b" in item for item in argv) else "dr.events.payments:0:100"
        adapter = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo"))
        report = adapter.validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "PASS")

    def test_consumer_offsets_outside_retention_are_blocked(self):
        def handler(argv):
            if any("kafka-a" in item for item in argv) and any("kafka-consumer-groups.sh" in item for item in argv):
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 50 60 10"
            if any("kafka-b" in item for item in argv) and any("kafka-consumer-groups.sh" in item for item in argv):
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 5 50 45"
            if "--time" in argv and "-2" in argv:
                return "A.dr.events.payments:0:10" if any("kafka-b" in item for item in argv) else "dr.events.payments:0:0"
            return "A.dr.events.payments:0:100" if any("kafka-b" in item for item in argv) else "dr.events.payments:0:100"
        adapter = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo"))
        report = adapter.validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "BLOCKED")

    def test_region_inspection_uses_mm2_remote_topic_on_target_region(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "deploy/kafka/config").mkdir(parents=True)
            (root / "deploy/kafka/config/mm2.properties").write_text(
                "A->B.enabled=true\nB->A.enabled=false\n", encoding="utf-8"
            )
            def handler(argv):
                if "--status" in argv:
                    return "kafka-a\nkafka-b\nmm2"
                if any("kafka-b" in item for item in argv) and any("kafka-broker-api-versions.sh" in item for item in argv):
                    return "api versions ok"
                if any("kafka-consumer-groups.sh" in item for item in argv):
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 5 10 5"
                if "--time" in argv and "-2" in argv:
                    return "A.dr.events.payments:0:0"
                return "A.dr.events.payments:0:10"
            report = KafkaLabAdapter(runner=FakeRunner(handler), root=root).inspect_region("B")
            self.assertEqual(report["observed_topic"], "A.dr.events.payments")
            self.assertIn("A.dr.events.payments:0", report["consumer_offsets"])

    def test_invalid_group_id_is_rejected(self):
        adapter = KafkaLabAdapter(runner=FakeRunner(lambda _: ""), root=Path("/repo"))
        with self.assertRaises(ValueError):
            adapter.consumer_group_offsets("A", "../bad")


if __name__ == "__main__":
    unittest.main()

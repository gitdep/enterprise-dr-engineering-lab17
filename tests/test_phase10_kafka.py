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


def offset_response(topic: str, values: dict[int, int]) -> str:
    return "\n".join(f"{topic}:{partition}:{offset}" for partition, offset in values.items())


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

    def test_compare_replication_uses_retained_lengths_not_absolute_offsets(self):
        def handler(argv):
            topic = argv[argv.index("--topic") + 1]
            region = "A" if "kafka-a" in argv else "B"
            time = int(argv[argv.index("--time") + 1])
            values = {
                ("A", "dr.events.payments", -2): {0: 100, 1: 200},
                ("A", "dr.events.payments", -1): {0: 200, 1: 300},
                ("B", "A.dr.events.payments", -2): {0: 0, 1: 0},
                ("B", "A.dr.events.payments", -1): {0: 100, 1: 100},
            }
            return offset_response(topic, values[(region, topic, time)])

        adapter = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo"))
        report = adapter.compare_replication("A", "B")
        self.assertEqual(report.status, "PASS")
        self.assertEqual(report.lag_by_partition, {0: 0, 1: 0})
        payload = report.to_dict()
        self.assertEqual(payload["source_retained_records"], {"0": 100, "1": 100})
        self.assertEqual(payload["target_retained_records"], {"0": 100, "1": 100})

    def test_compare_replication_blocks_retained_length_lag(self):
        def handler(argv):
            topic = argv[argv.index("--topic") + 1]
            region = "A" if "kafka-a" in argv else "B"
            time = int(argv[argv.index("--time") + 1])
            values = {
                ("A", "dr.events.payments", -2): {0: 0},
                ("A", "dr.events.payments", -1): {0: 100},
                ("B", "A.dr.events.payments", -2): {0: 0},
                ("B", "A.dr.events.payments", -1): {0: 98},
            }
            return offset_response(topic, values[(region, topic, time)])

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).compare_replication("A", "B")
        self.assertEqual(report.status, "BLOCKED")
        self.assertEqual(report.lag_by_partition, {0: 2})
        self.assertTrue(any("retained log length differs" in item for item in report.blockers))

    def test_compare_replication_blocks_partition_set_mismatch(self):
        def handler(argv):
            topic = argv[argv.index("--topic") + 1]
            region = "A" if "kafka-a" in argv else "B"
            time = int(argv[argv.index("--time") + 1])
            values = {
                ("A", -2): {0: 0, 1: 0}, ("A", -1): {0: 100, 1: 100},
                ("B", -2): {0: 0}, ("B", -1): {0: 100},
            }
            return offset_response(topic, values[(region, time)])

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).compare_replication("A", "B")
        self.assertEqual(report.status, "BLOCKED")
        self.assertTrue(any("partition sets" in x for x in report.blockers))

    def test_compare_replication_blocks_invalid_offset_ranges(self):
        def handler(argv):
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            if "kafka-a" in argv:
                return offset_response(topic, {0: 10 if time == -2 else 9})
            return offset_response(topic, {0: 0 if time == -2 else 10})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).compare_replication("A", "B")
        self.assertEqual(report.status, "BLOCKED")

    def test_consumer_offsets_require_equal_remaining_lag_not_equal_numeric_offsets(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                if "kafka-a" in argv:
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 50 60 10"
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 40 50 10"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            if "kafka-a" in argv:
                return offset_response(topic, {0: 0 if time == -2 else 60})
            return offset_response(topic, {0: 0 if time == -2 else 50})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["checks"][0]["source_committed_offset"], 50)
        self.assertEqual(report["checks"][0]["target_translated_offset"], 40)
        self.assertEqual(report["checks"][0]["source_lag_records"], 10)
        self.assertEqual(report["checks"][0]["target_lag_records"], 10)

    def test_consumer_offsets_outside_target_retention_are_blocked(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                if "kafka-a" in argv:
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 50 60 10"
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 5 50 45"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            if "kafka-a" in argv:
                return offset_response(topic, {0: 0 if time == -2 else 60})
            return offset_response(topic, {0: 10 if time == -2 else 50})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("outside target retained bounds" in item for item in report["blockers"]))

    def test_consumer_offsets_block_when_translated_remaining_lag_differs(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                if "kafka-a" in argv:
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 50 60 10"
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 35 50 15"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            if "kafka-a" in argv:
                return offset_response(topic, {0: 0 if time == -2 else 60})
            return offset_response(topic, {0: 0 if time == -2 else 50})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("translated consumer lag differs" in item for item in report["blockers"]))

    def test_consumer_offsets_block_when_target_group_has_no_committed_offsets(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                if "kafka-a" in argv:
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 50 60 10"
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 - 50 -"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            return offset_response(topic, {0: 0 if time == -2 else 60})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("no MM2-translated committed offsets" in item for item in report["blockers"]))

    def test_translated_consumer_offsets_block_when_target_group_is_active(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                if "kafka-a" in argv:
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID\ng dr.events.payments 0 50 60 10 - - -"
                return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID\ng A.dr.events.payments 0 50 60 10 active-consumer /127.0.0.1 client"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            return offset_response(topic, {0: 0 if time == -2 else 60})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["target_active_members"], ["active-consumer"])
        self.assertTrue(any("target consumer group has active members" in item for item in report["blockers"]))

    def test_consumer_offsets_allow_uncommitted_empty_topic_partitions(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                topic = "dr.events.payments" if "kafka-a" in argv else "A.dr.events.payments"
                return f"GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng {topic} 1 5 10 5"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            return offset_response(topic, {0: 0 if time == -2 else 0, 1: 0 if time == -2 else 10})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["offset_coverage"]["topic_partitions"], 2)
        self.assertEqual(report["offset_coverage"]["validated_partitions"], 1)

    def test_consumer_offset_translation_blocks_when_target_partition_is_missing(self):
        def handler(argv):
            if any("kafka-consumer-groups.sh" in item for item in argv):
                topic = "dr.events.payments" if "kafka-a" in argv else "A.dr.events.payments"
                partition = 1 if "kafka-a" in argv else 0
                return f"GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng {topic} {partition} 5 10 5"
            topic = argv[argv.index("--topic") + 1]
            time = int(argv[argv.index("--time") + 1])
            return offset_response(topic, {0: 0 if time == -2 else 10, 1: 0 if time == -2 else 10})

        report = KafkaLabAdapter(runner=FakeRunner(handler), root=Path("/repo")).validate_translated_consumer_offsets("A", "B")
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("same committed partition set" in item for item in report["blockers"]))

    def test_region_inspection_uses_mm2_remote_topic_on_target_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "deploy/kafka/config").mkdir(parents=True)
            (root / "deploy/kafka/config/mm2.properties").write_text(
                "A->B.enabled=true\nB->A.enabled=false\n", encoding="utf-8"
            )

            def handler(argv):
                if "--status" in argv:
                    return "kafka-a\nkafka-b\nmm2"
                if any("kafka-broker-api-versions.sh" in item for item in argv):
                    return "api versions ok"
                if any("kafka-consumer-groups.sh" in item for item in argv):
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 5 10 5"
                if "--time" in argv and "-2" in argv:
                    return "A.dr.events.payments:0:0"
                return "A.dr.events.payments:0:10"

            report = KafkaLabAdapter(runner=FakeRunner(handler), root=root).inspect_region("B")
            self.assertEqual(report["observed_topic"], "A.dr.events.payments")
            self.assertIn("A.dr.events.payments:0", report["consumer_offsets"])

    def test_kafka_acceptance_checks_both_topics_and_mm2_group_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "deploy/kafka/config"
            config.mkdir(parents=True)
            (config / "mm2.properties").write_text(
                "A->B.enabled=true\nB->A.enabled=false\n", encoding="utf-8"
            )

            def handler(argv):
                if "--status" in argv:
                    return "kafka-a\nkafka-b\nmm2"
                if any("kafka-broker-api-versions.sh" in item for item in argv):
                    return "api versions ok"
                if any("kafka-consumer-groups.sh" in item for item in argv):
                    if "kafka-a" in argv:
                        return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng dr.events.payments 0 90 100 10"
                    return "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG\ng A.dr.events.payments 0 90 100 10"
                topic = argv[argv.index("--topic") + 1]
                time = int(argv[argv.index("--time") + 1])
                region = "A" if "kafka-a" in argv else "B"
                topic_kind = "payments" if "payments" in topic else "probe"
                values = {
                    ("A", "payments", -2): {0: 0}, ("A", "payments", -1): {0: 100},
                    ("B", "payments", -2): {0: 0}, ("B", "payments", -1): {0: 100},
                    ("A", "probe", -2): {0: 0}, ("A", "probe", -1): {0: 25},
                    ("B", "probe", -2): {0: 0}, ("B", "probe", -1): {0: 25},
                }
                return offset_response(topic, values[(region, topic_kind, time)])

            evidence = KafkaLabAdapter(runner=FakeRunner(handler), root=root).kafka_acceptance()
            self.assertEqual(evidence["status"], "PASS")
            self.assertEqual(evidence["replication_status"], "PASS")
            self.assertEqual(set(evidence["topics"]), {"dr.events.payments", "dr.events.replication-probe"})
            self.assertFalse(evidence["mutations_performed"])

    def test_invalid_group_id_is_rejected(self):
        adapter = KafkaLabAdapter(runner=FakeRunner(lambda _: ""), root=Path("/repo"))
        with self.assertRaises(ValueError):
            adapter.consumer_group_offsets("A", "../bad")


if __name__ == "__main__":
    unittest.main()

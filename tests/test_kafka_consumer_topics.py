from __future__ import annotations

import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "deploy" / "kafka"
sys.path.insert(0, str(APP_DIR))
from app.topics import parse_topics  # noqa: E402


class KafkaConsumerTopicsTests(unittest.TestCase):
    def test_single_topic_preserves_legacy_behavior(self):
        self.assertEqual(parse_topics("dr.events.payments"), ["dr.events.payments"])

    def test_multi_topic_accepts_region_local_and_remote_topics(self):
        self.assertEqual(
            parse_topics("dr.events.payments", "A.dr.events.payments,dr.events.payments"),
            ["A.dr.events.payments", "dr.events.payments"],
        )

    def test_multi_topic_rejects_empty_and_duplicate_topics(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            parse_topics("dr.events.payments", " , ")
        with self.assertRaisesRegex(ValueError, "duplicates"):
            parse_topics("dr.events.payments", "A.dr.events.payments,A.dr.events.payments")

    def test_multi_topic_rejects_unsafe_names(self):
        with self.assertRaisesRegex(ValueError, "invalid Kafka topic"):
            parse_topics("dr.events.payments", "valid.topic,../unsafe")


if __name__ == "__main__":
    unittest.main()

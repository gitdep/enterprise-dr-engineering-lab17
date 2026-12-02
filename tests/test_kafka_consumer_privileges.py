from __future__ import annotations

import unittest
from pathlib import Path


class KafkaConsumerPrivilegeTests(unittest.TestCase):
    def test_immutable_dedup_lookup_does_not_require_update_privilege(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "deploy" / "kafka" / "app" / "consumer.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("FOR UPDATE", source.upper())


if __name__ == "__main__":
    unittest.main()

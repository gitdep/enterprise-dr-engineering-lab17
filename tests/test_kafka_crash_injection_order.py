from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class KafkaCrashInjectionOrderTests(unittest.TestCase):
    def test_fault_injection_is_after_db_persist_and_before_offset_commit(self):
        source = (ROOT / "deploy/kafka/app/consumer.py").read_text(encoding="utf-8")
        persist_at = source.index("persist_idempotently(args.database_url, args.group_id, event)")
        fault_at = source.index("os._exit(86)")
        offset_commit_at = source.index("consumer.commit(message=message, asynchronous=False)")
        self.assertLess(persist_at, fault_at)
        self.assertLess(fault_at, offset_commit_at)
        self.assertIn("os._exit deliberately bypasses", source)

    def test_standalone_runner_does_not_reset_or_delete_lab_volumes(self):
        source = (ROOT / "scripts/kafka/consumer-crash-recovery-test.sh").read_text(encoding="utf-8")
        self.assertIn("--create --topic \"$topic\"", source)
        self.assertIn("--session-timeout-ms 6000 --crash-after-db-commit", source)
        self.assertIn("--idle-timeout-sec 30", source)
        self.assertNotIn("down -v", source)
        self.assertNotIn("volume rm", source)


if __name__ == "__main__":
    unittest.main()

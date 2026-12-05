from __future__ import annotations

import unittest
from pathlib import Path

from scripts.phase10.replay_guard import ReplayDisposition, ReplayGuard


class ReplayGuardTests(unittest.TestCase):
    def test_new_event_is_apply(self):
        decision = ReplayGuard().classify("event-1", "key-1", "payload")
        self.assertIs(decision.disposition, ReplayDisposition.APPLY)

    def test_exact_redelivery_is_duplicate(self):
        guard = ReplayGuard()
        guard.classify("event-1", "key-1", "payload")
        decision = guard.classify("event-1", "key-1", "payload")
        self.assertIs(decision.disposition, ReplayDisposition.DUPLICATE)

    def test_same_event_different_payload_is_conflict(self):
        guard = ReplayGuard()
        guard.classify("event-1", "key-1", "payload")
        decision = guard.classify("event-1", "key-1", "altered")
        self.assertIs(decision.disposition, ReplayDisposition.CONFLICT)

    def test_same_key_different_event_is_conflict(self):
        guard = ReplayGuard()
        guard.classify("event-1", "key-1", "payload")
        decision = guard.classify("event-2", "key-1", "payload")
        self.assertIs(decision.disposition, ReplayDisposition.CONFLICT)

    def test_invalid_identity_is_rejected(self):
        with self.assertRaises(ValueError):
            ReplayGuard().classify("", "key-1", "payload")

    def test_sql_contract_has_append_only_guard_and_atomicity_guidance(self):
        path = Path(__file__).resolve().parents[1] / "scripts/phase10/sql/001_replay_guard.sql"
        sql = path.read_text(encoding="utf-8")
        self.assertIn("ON CONFLICT DO NOTHING", sql)
        self.assertIn("RETURN 'DUPLICATE'", sql)
        self.assertIn("RETURN 'CONFLICT'", sql)
        self.assertIn("BEFORE UPDATE", sql)
        self.assertIn("BEFORE DELETE", sql)
        self.assertIn("SAME database transaction", sql)
        self.assertIn("FOR UPDATE SKIP LOCKED", sql)
        self.assertIn("claim_outbox_batch", sql)
        self.assertIn("mark_outbox_published", sql)
        self.assertIn("enqueue_event", sql)
        self.assertIn("outbox_delivery_attempts", sql)
        self.assertIn("REVOKE ALL ON TABLE dr_recovery.transactional_outbox FROM dr_app", sql)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest

from scripts.phase10.recovery import build_recovery_point_report


class RecoveryPointReportTests(unittest.TestCase):
    def base(self):
        pg = {
            "status": "PASS", "primary_region": "A", "standby_region": "B", "wal_lag_bytes": 0,
            "regions": {"A": {"current_lsn": "0/10"}, "B": {"last_replay_at": "2026-12-04T10:00:00+00:00"}},
            "blockers": [],
        }
        kafka = {"status": "PASS", "lag_by_partition": {"0": 0}, "blockers": []}
        consumer = {"status": "PASS", "checks": [], "blockers": []}
        ledger = {"status": "PASS", "blockers": [], "cross_region_digest_match": True}
        return pg, kafka, consumer, ledger

    def test_all_evidence_passes(self):
        report = build_recovery_point_report(*self.base())
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["decision"], "DATA_CONSISTENCY_EVIDENCE_PASS")
        self.assertIsNone(report["rpo_evidence"]["rpo_seconds"])

    def test_unknown_evidence_fails_closed(self):
        pg, kafka, consumer, ledger = self.base()
        consumer["status"] = "UNKNOWN"
        report = build_recovery_point_report(pg, kafka, consumer, ledger)
        self.assertEqual(report["status"], "UNKNOWN")
        self.assertEqual(report["decision"], "NO_GO")

    def test_blocked_evidence_is_a_fail(self):
        pg, kafka, consumer, ledger = self.base()
        kafka["status"] = "BLOCKED"
        kafka["blockers"] = ["offset mismatch"]
        report = build_recovery_point_report(pg, kafka, consumer, ledger)
        self.assertEqual(report["status"], "FAIL")

    def test_authority_region_must_match_observed_primary(self):
        pg, kafka, consumer, ledger = self.base()
        report = build_recovery_point_report(pg, kafka, consumer, ledger, expected_authority_region="B")
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("authority" in item for item in report["blockers"]))

    def test_rpo_seconds_are_not_fabricated(self):
        report = build_recovery_point_report(*self.base())
        self.assertIsNone(report["rpo_evidence"]["rpo_seconds"])
        self.assertIn("Not inferred", report["rpo_evidence"]["rpo_seconds_reason"])


if __name__ == "__main__":
    unittest.main()

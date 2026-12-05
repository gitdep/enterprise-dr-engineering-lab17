from __future__ import annotations

import unittest

from scripts.phase10.full_acceptance import build_full_phase10_acceptance, evaluate_pitr_acceptance


class FullPhase10AcceptanceTests(unittest.TestCase):
    def valid_pitr(self):
        return {
            "status": "PASS",
            "run_id": "test-run",
            "pre_target_data_present": True,
            "post_target_data_absent": True,
            "system_identifier_matches": True,
            "wal_archive_read_only_in_restore": True,
            "source_profile_volumes_preserved": True,
            "network": "none",
            "phase7_runtime_mutated": False,
            "is_in_recovery": False,
            "source_system_identifier": "123",
            "restored_system_identifier": "123",
            "expected_markers": ["BASELINE", "BEFORE_TARGET"],
            "observed_markers": ["BASELINE", "BEFORE_TARGET"],
            "blockers": [],
        }

    def live(self):
        return {
            "status": "PASS",
            "checks": {
                "postgres_replication": "PASS",
                "kafka_replication": "PASS",
                "consumer_offset_translation": "PASS",
                "business_ledger": "PASS",
            },
            "blockers": [],
            "recovery_capabilities": {"time_targeted_pitr": {"pitr_ready": False, "archive_mode": "off"}},
            "authority_matches_postgres_writer": None,
        }

    def test_pitr_acceptance_requires_pre_target_and_excludes_post_target(self):
        report = evaluate_pitr_acceptance(self.valid_pitr())
        self.assertEqual(report["status"], "PASS")
        bad = self.valid_pitr()
        bad["observed_markers"].append("AFTER_TARGET")
        report = evaluate_pitr_acceptance(bad)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("AFTER_TARGET" in item for item in report["blockers"]))

    def test_pitr_acceptance_fails_closed_for_phase7_mutation_or_network(self):
        bad = self.valid_pitr()
        bad["phase7_runtime_mutated"] = True
        bad["network"] = "bridge"
        report = evaluate_pitr_acceptance(bad)
        self.assertEqual(report["status"], "FAIL")

    def test_full_phase10_acceptance_passes_with_explicit_scope_limitations(self):
        pitr = evaluate_pitr_acceptance(self.valid_pitr())
        restore = {"status": "PASS", "blockers": [], "discovered_tables": ["processed_events"]}
        exercise = {"passed": True, "scenario_count": 7}
        report = build_full_phase10_acceptance(self.live(), restore, pitr, exercise, pitr_report_path="pitr.json")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["decision"], "LOCAL_LAB_PHASE10_ACCEPTED_WITH_SCOPE_LIMITATIONS")
        self.assertIsNone(report["rpo_seconds"])
        self.assertIn("CONTRACT_ONLY", report["phase10_7_runtime_integration"])
        self.assertFalse(report["evidence"]["live_phase7_pitr_preflight"]["pitr_ready"])

    def test_full_phase10_acceptance_fails_when_any_required_evidence_is_blocked(self):
        live = self.live()
        live["checks"]["kafka_replication"] = "FAIL"
        restore = {"status": "PASS", "blockers": []}
        report = build_full_phase10_acceptance(
            live, restore, evaluate_pitr_acceptance(self.valid_pitr()), {"passed": True}, pitr_report_path="pitr.json"
        )
        self.assertEqual(report["status"], "NO_GO")
        self.assertTrue(any("10.3_kafka_a_b_topic_replication is FAIL" in item for item in report["blockers"]))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest

from scripts.phase10.restore_validation import build_restore_data_report, EXPECTED_TABLES


class RestoreDataValidationTests(unittest.TestCase):
    def _valid(self):
        return build_restore_data_report(
            database="dr_lab", is_in_recovery=False,
            system_identifier="7713392641782960155",
            expected_system_identifier="7713392641782960155",
            discovered_tables=list(EXPECTED_TABLES),
            ledger_raw="15|15|0|aaa|15|15|0|bbb|0|0|30|ccc",
        )

    def test_valid_restored_ledger_passes(self):
        report = self._valid()
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["system_identifier_matches_backup"])
        self.assertEqual(report["ledger"]["processed_events"]["rows"], 15)
        self.assertEqual(report["ledger"]["consumer_delivery_attempts"]["rows"], 30)

    def test_duplicate_idempotency_key_fails(self):
        report = build_restore_data_report(
            database="dr_lab", is_in_recovery=False,
            system_identifier="1", expected_system_identifier="1",
            discovered_tables=list(EXPECTED_TABLES),
            ledger_raw="15|14|0|aaa|15|15|0|bbb|0|0|30|ccc",
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("duplicate" in item for item in report["blockers"]))

    def test_null_idempotency_key_fails(self):
        report = build_restore_data_report(
            database="dr_lab", is_in_recovery=False,
            system_identifier="1", expected_system_identifier="1",
            discovered_tables=list(EXPECTED_TABLES),
            ledger_raw="15|14|1|aaa|15|14|1|bbb|0|0|30|ccc",
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("NULL" in item for item in report["blockers"]))

    def test_orphan_payment_effect_fails(self):
        report = build_restore_data_report(
            database="dr_lab", is_in_recovery=False,
            system_identifier="1", expected_system_identifier="1",
            discovered_tables=list(EXPECTED_TABLES),
            ledger_raw="15|15|0|aaa|15|15|0|bbb|0|1|30|ccc",
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("without processed_events" in item for item in report["blockers"]))

    def test_missing_required_table_fails(self):
        report = build_restore_data_report(
            database="dr_lab", is_in_recovery=False,
            system_identifier="1", expected_system_identifier="1",
            discovered_tables=["processed_events", "payment_effects"],
            ledger_raw=None,
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertIsNone(report["ledger"])

    def test_wrong_system_identifier_fails(self):
        report = build_restore_data_report(
            database="dr_lab", is_in_recovery=False,
            system_identifier="2", expected_system_identifier="1",
            discovered_tables=list(EXPECTED_TABLES),
            ledger_raw="15|15|0|aaa|15|15|0|bbb|0|0|30|ccc",
        )
        self.assertEqual(report["status"], "FAIL")

    def test_standby_state_fails(self):
        report = build_restore_data_report(
            database="dr_lab", is_in_recovery=True,
            system_identifier="1", expected_system_identifier="1",
            discovered_tables=list(EXPECTED_TABLES),
            ledger_raw="15|15|0|aaa|15|15|0|bbb|0|0|30|ccc",
        )
        self.assertEqual(report["status"], "FAIL")

    def test_adapter_runs_validation_in_no_network_container_and_cleans_up(self):
        import json
        import tempfile
        from pathlib import Path
        from scripts.phase10.postgres import PostgresLabAdapter

        class FakeRunner:
            def __init__(self):
                self.calls = []
            def run(self, argv, *, timeout=30):
                argv = list(argv)
                self.calls.append(argv)
                if argv[:2] == ["docker", "exec"] and "psql" in argv:
                    if "-Atqc" in argv:
                        return "dr_lab|false|7713392641782960155"
                    if "information_schema.tables" in argv[-1]:
                        return "consumer_delivery_attempts\npayment_effects\nprocessed_events"
                    if "-F" in argv:
                        return "15|15|0|aaa|15|15|0|bbb|0|0|30|ccc"
                if argv[:2] == ["docker", "create"]:
                    return "container-id"
                return ""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            tool_dir = root / "deploy/phase10"
            tool_dir.mkdir(parents=True)
            (tool_dir / "Dockerfile.postgres-tools").write_text("FROM local-test-image\n", encoding="utf-8")
            backup = Path(tmp) / "run" / "basebackup"
            backup.mkdir(parents=True)
            (backup / "backup_manifest").write_text("{}", encoding="utf-8")
            (backup.parent / "backup-report.json").write_text(
                json.dumps({"system_identifier": "7713392641782960155"}), encoding="utf-8"
            )
            runner = FakeRunner()
            report = PostgresLabAdapter(runner=runner, root=root).restore_validate(backup)
            self.assertEqual(report["status"], "PASS")
            create = next(call for call in runner.calls if call[:2] == ["docker", "create"])
            self.assertIn("none", create)
            self.assertTrue(any(call[:3] == ["docker", "rm", "-f"] for call in runner.calls))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from pathlib import Path

from scripts.phase10.postgres import PostgresLabAdapter, POSTGRES_TOOLS_IMAGE, lsn_to_int


class FakeRunner:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def run(self, argv, *, timeout=30):
        argv = list(argv)
        self.calls.append((argv, timeout))
        for predicate, response in self.responses:
            if predicate(argv):
                if isinstance(response, Exception):
                    raise response
                return response
        raise AssertionError(f"unexpected command: {argv}")


def psql_pred(region):
    service = f"pg-{region.lower()}"
    return lambda argv: "exec" in argv and service in argv and "psql" in argv


class PostgresEvidenceTests(unittest.TestCase):
    def test_lsn_parser(self):
        self.assertEqual(lsn_to_int("0/00000010"), 16)
        self.assertEqual(lsn_to_int("1/00000000"), 1 << 32)
        self.assertIsNone(lsn_to_int(None))

    def test_lsn_parser_rejects_invalid_value(self):
        with self.assertRaises(ValueError):
            lsn_to_int("not-a-lsn")

    def test_pair_accepts_one_primary_one_streaming_standby(self):
        services = lambda a: "pg-a\npg-b" if "ps" in a and "--status" in a else None
        primary = "primary|12345|2|0/2000100|||0|1||replica|off|false|"
        standby = "standby|12345|2|0/2000000|0/2000100|0/2000000|0|0|streaming|replica|off|false|2026-12-04 10:00:00+00"
        runner = FakeRunner([
            (lambda a: "--status" in a, "pg-a\npg-b"),
            (psql_pred("A"), primary),
            (psql_pred("B"), standby),
        ])
        report = PostgresLabAdapter(runner=runner, root=Path("/repo")).inspect_pair()
        self.assertEqual(report.status, "PASS")
        self.assertEqual(report.primary_region, "A")
        self.assertEqual(report.standby_region, "B")
        self.assertEqual(report.wal_lag_bytes, 256)
        self.assertTrue(report.same_system_identifier)

    def test_pair_blocks_two_primaries(self):
        primary = "primary|12345|2|0/2000100|||0|0||replica|off|false|"
        runner = FakeRunner([
            (lambda a: "--status" in a, "pg-a\npg-b"),
            (psql_pred("A"), primary),
            (psql_pred("B"), primary),
        ])
        report = PostgresLabAdapter(runner=runner, root=Path("/repo")).inspect_pair()
        self.assertEqual(report.status, "BLOCKED")
        self.assertFalse(report.exactly_one_primary_and_standby)

    def test_pair_blocks_different_system_identifiers(self):
        primary = "primary|12345|2|0/2000100|||0|1||replica|off|false|"
        standby = "standby|99999|2|0/2000000|0/2000100|0/2000000|0|0|streaming|replica|off|false|"
        runner = FakeRunner([
            (lambda a: "--status" in a, "pg-a\npg-b"),
            (psql_pred("A"), primary),
            (psql_pred("B"), standby),
        ])
        report = PostgresLabAdapter(runner=runner, root=Path("/repo")).inspect_pair()
        self.assertEqual(report.status, "BLOCKED")
        self.assertFalse(report.same_system_identifier)

    def test_pair_blocks_missing_services(self):
        runner = FakeRunner([(lambda a: "--status" in a, "pg-a")])
        report = PostgresLabAdapter(runner=runner, root=Path("/repo")).inspect_pair()
        self.assertEqual(report.status, "BLOCKED")
        self.assertTrue(any("both pg-a and pg-b" in item for item in report.blockers))

    def test_pitr_preflight_blocks_when_archiving_is_off(self):
        primary = "primary|12345|2|0/2000100|||0|1||replica|off|false|"
        standby = "standby|12345|2|0/2000000|0/2000100|0/2000000|0|0|streaming|replica|off|false|"
        runner = FakeRunner([
            (lambda a: "--status" in a, "pg-a\npg-b"),
            (psql_pred("A"), primary),
            (psql_pred("B"), standby),
        ])
        report = PostgresLabAdapter(runner=runner, root=Path("/repo")).pitr_preflight()
        self.assertFalse(report["pitr_ready"])
        self.assertEqual(report["status"], "BLOCKED")

    def test_basebackup_command_uses_ephemeral_replication_passfile(self):
        adapter = PostgresLabAdapter(runner=FakeRunner([]), root=Path("/repo"))
        command = adapter._basebackup_shell("pg-a", "dr_repl", "/tmp/backup-1", "/tmp/pass-1")
        self.assertIn("REPLICATION_PASSWORD", command)
        self.assertIn("PGPASSFILE=/tmp/pass-1", command)
        self.assertIn("pg-a", command)
        self.assertIn("replication", command)
        self.assertIn("dr_repl", command)
        self.assertIn("--no-password", command)
        self.assertNotIn("pg_verifybackup", command)
        self.assertNotIn("local_only_replication_password", command)

    def test_basebackup_refuses_non_healthy_pair_before_docker_copy(self):
        runner = FakeRunner([(lambda a: "--status" in a, "pg-a" )])
        adapter = PostgresLabAdapter(runner=runner, root=Path("/repo"))
        with self.assertRaisesRegex(RuntimeError, "refusing base backup"):
            adapter.create_base_backup(output_root=Path("/tmp/phase10-never-created"))
        self.assertFalse(any(a[:2] == ["docker", "cp"] for a, _ in runner.calls))

    def test_region_rejects_invalid_region(self):
        adapter = PostgresLabAdapter(runner=FakeRunner([]), root=Path("/repo"))
        with self.assertRaises(ValueError):
            adapter.inspect_region("C", ())


if __name__ == "__main__":
    unittest.main()

class RestoreSmokeTests(unittest.TestCase):
    def test_restore_smoke_uses_no_network_and_always_removes_disposable_container(self):
        import json
        import tempfile

        class RestoreRunner:
            def __init__(self):
                self.calls = []
            def run(self, argv, *, timeout=30):
                argv = list(argv)
                self.calls.append(argv)
                if argv[:2] == ["docker", "exec"] and "psql" in argv:
                    return "dr_lab|false|12345"
                if argv[:2] == ["docker", "create"]:
                    return "container-id"
                return ""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            tool_dir = root / "deploy/phase10"
            tool_dir.mkdir(parents=True)
            (tool_dir / "Dockerfile.postgres-tools").write_text("FROM local-test-image\n", encoding="utf-8")
            backup = Path(tmp) / "backup"
            backup.mkdir()
            (backup / "backup_manifest").write_text(json.dumps({"Files": []}), encoding="utf-8")
            runner = RestoreRunner()
            adapter = PostgresLabAdapter(runner=runner, root=root)
            report = adapter.restore_smoke(backup)
            self.assertEqual(report["status"], "PASS")
            create = next(call for call in runner.calls if call[:2] == ["docker", "create"])
            self.assertIn("none", create)
            self.assertIn(POSTGRES_TOOLS_IMAGE, create)
            self.assertTrue(any(call[:3] == ["docker", "rm", "-f"] for call in runner.calls))

    def test_restore_smoke_rejects_directory_without_manifest(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            adapter = PostgresLabAdapter(runner=FakeRunner([]), root=Path("/repo"))
            with self.assertRaisesRegex(ValueError, "backup_manifest"):
                adapter.restore_smoke(Path(tmp))

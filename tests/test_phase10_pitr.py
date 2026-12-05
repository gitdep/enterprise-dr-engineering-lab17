from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.phase10.pitr import (
    PITR_ARCHIVE_VOLUME,
    PITR_DATA_VOLUME,
    PITR_PROFILE_CONTAINER,
    PitrProfileAdapter,
    build_pitr_acceptance_report,
)
from scripts.phase10.runner import CommandError


class PitrAcceptanceTests(unittest.TestCase):
    def _valid(self, **overrides):
        values = {
            "run_id": "20261205T120000Z-a1b2c3d4",
            "target_time": "2026-12-05 12:00:10.123456+00:00",
            "expected_markers": ["BASELINE", "BEFORE_TARGET"],
            "observed_markers": ["BASELINE", "BEFORE_TARGET"],
            "source_system_identifier": "7713392641782960155",
            "restored_system_identifier": "7713392641782960155",
            "is_in_recovery": False,
            "archived_segment": "00000005000000000000000A",
            "archive_stats": {
                "archived_count": 4,
                "failed_count": 0,
                "last_archived_wal": "00000005000000000000000A",
            },
        }
        values.update(overrides)
        return build_pitr_acceptance_report(**values)

    def test_targeted_recovery_passes_with_pre_target_only(self):
        report = self._valid()
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["pre_target_data_present"])
        self.assertTrue(report["post_target_data_absent"])
        self.assertTrue(report["system_identifier_matches"])

    def test_recovery_fails_when_post_target_marker_is_present(self):
        report = self._valid(
            observed_markers=["AFTER_TARGET", "BASELINE", "BEFORE_TARGET"]
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["post_target_data_absent"])

    def test_recovery_fails_when_pre_target_marker_is_missing(self):
        report = self._valid(observed_markers=["BASELINE"])
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["pre_target_data_present"])

    def test_recovery_fails_on_system_identifier_mismatch(self):
        report = self._valid(restored_system_identifier="different")
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["system_identifier_matches"])

    def test_recovery_fails_if_server_remains_in_recovery(self):
        report = self._valid(is_in_recovery=True)
        self.assertEqual(report["status"], "FAIL")

    def test_recovery_fails_without_archived_wal_evidence(self):
        report = self._valid(archive_stats={"archived_count": 0, "failed_count": 0})
        self.assertEqual(report["status"], "FAIL")

    def test_recovery_fails_if_archiver_has_failures(self):
        report = self._valid(
            archive_stats={"archived_count": 4, "failed_count": 1}
        )
        self.assertEqual(report["status"], "FAIL")

    def test_recovery_fails_for_invalid_segment_name(self):
        report = self._valid(archived_segment="../not-a-wal-file")
        self.assertEqual(report["status"], "FAIL")

    def test_profile_create_uses_a_new_no_network_clone_and_never_phase7_compose(self):
        class FakeRunner:
            def __init__(self):
                self.calls = []

            def run(self, argv, *, timeout=30):
                argv = list(argv)
                self.calls.append(argv)
                if argv[:3] in (
                    ["docker", "container", "inspect"],
                    ["docker", "volume", "inspect"],
                ):
                    raise CommandError(argv, 1, "", "not found")
                if argv[:2] == ["docker", "exec"] and "pg_isready" in argv:
                    return "accepting connections"
                if argv[:2] == ["docker", "exec"] and "psql" in argv:
                    sql = argv[-1]
                    if "current_setting('archive_mode')" in sql and "current_setting('archive_command')" in sql:
                        return "dr_lab|false|on|replica|7713392641782960155|/usr/local/bin/phase10-pitr-archive-wal %p %f"
                    return "dr_lab|false|7713392641782960155"
                return ""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            (root / "deploy/phase10").mkdir(parents=True)
            (root / "deploy/phase10/Dockerfile.postgres-tools").write_text(
                "FROM test-image\n", encoding="utf-8"
            )
            backup = Path(tmp) / "backup-run" / "basebackup"
            backup.mkdir(parents=True)
            (backup / "backup_manifest").write_text("{}", encoding="utf-8")
            (backup.parent / "backup-report.json").write_text(
                '{"system_identifier":"7713392641782960155"}', encoding="utf-8"
            )
            runner = FakeRunner()
            report = PitrProfileAdapter(runner=runner, root=root).profile_create(backup)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["network"], "none")
            self.assertEqual(report["archive_mode"], "on")
            source_create = next(
                call for call in runner.calls
                if call[:2] == ["docker", "create"] and PITR_PROFILE_CONTAINER in call
            )
            self.assertIn("none", source_create)
            self.assertIn(f"type=volume,src={PITR_DATA_VOLUME},dst=/pitr-data", source_create)
            self.assertIn(f"type=volume,src={PITR_ARCHIVE_VOLUME},dst=/wal-archive", source_create)
            self.assertIn("archive_mode=on", source_create)
            self.assertIn("listen_addresses=127.0.0.1", source_create)
            self.assertFalse(any("deploy/postgres/compose.yaml" in str(call) for call in runner.calls))

    def test_pitr_acceptance_mounts_archive_read_only_and_cleans_restore_container(self):
        class FakeRunner:
            def __init__(self):
                self.calls = []

            def run(self, argv, *, timeout=30):
                argv = list(argv)
                self.calls.append(argv)
                if argv[:3] == ["docker", "container", "inspect"]:
                    return "{}"
                if argv[:3] == ["docker", "inspect", "--format"]:
                    if "{{.State.Running}}" in argv:
                        return "true"
                    return "source-container-id"
                if argv[:2] == ["docker", "exec"] and "pg_isready" in argv:
                    return "accepting connections"
                if argv[:2] == ["docker", "exec"] and "psql" in argv:
                    sql = argv[-1]
                    if (
                        "current_setting('archive_mode')" in sql
                        and "current_setting('archive_command')" in sql
                        and "pg_stat_archiver" in sql
                    ):
                        return "dr_lab|false|on|replica|7713392641782960155|/usr/local/bin/phase10-pitr-archive-wal %p %f|3|0|00000005000000000000000A"
                    if "current_setting('archive_mode')" in sql and "current_setting('archive_command')" in sql:
                        return "dr_lab|false|on|replica|7713392641782960155|/usr/local/bin/phase10-pitr-archive-wal %p %f"
                    if "FROM pg_stat_archiver" in sql:
                        return "3|0|00000005000000000000000A"
                    if "current_database()" in sql:
                        return "dr_lab|false|7713392641782960155"
                    if "system_identifier::text" in sql:
                        return "7713392641782960155"
                    if "to_char(clock_timestamp()" in sql:
                        return "2026-12-05 12:00:10.123456+00:00"
                    if "pg_walfile_name" in sql:
                        return "00000005000000000000000A"
                    if "string_agg(marker" in sql:
                        return "BASELINE,BEFORE_TARGET"
                    return ""
                if argv[:2] == ["docker", "exec"] and "test" in argv:
                    return ""
                if argv[:2] == ["docker", "cp"] and ":/" in argv[-1]:
                    return ""
                if argv[:2] == ["docker", "cp"] and ":/" not in argv[-1]:
                    destination = Path(argv[-1])
                    destination.mkdir(parents=True, exist_ok=True)
                    (destination / "backup_manifest").write_text("{}", encoding="utf-8")
                    return ""
                return ""

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            (root / "deploy/postgres").mkdir(parents=True)
            (root / "deploy/postgres/.env").write_text(
                "POSTGRES_USER=dr_admin\nPOSTGRES_DB=dr_lab\n", encoding="utf-8"
            )
            runner = FakeRunner()
            adapter = PitrProfileAdapter(runner=runner, root=root, ready_timeout=1, poll_interval=0)
            report = adapter.run_acceptance()
            self.assertEqual(report["status"], "PASS")
            backup_verify_call = next(
                call for call in runner.calls
                if call[:3] == ["docker", "exec", PITR_PROFILE_CONTAINER]
                and "pg_basebackup" in " ".join(call)
            )
            self.assertIn("/usr/lib/postgresql/18/bin/pg_verifybackup", " ".join(backup_verify_call))
            restore_verify_call = next(
                call for call in runner.calls
                if call[:3] == ["docker", "exec", "--user"]
                and "/usr/lib/postgresql/18/bin/pg_verifybackup" in call
            )
            self.assertTrue(restore_verify_call)
            restore_create = next(
                call for call in runner.calls
                if call[:2] == ["docker", "create"] and any("dr-phase10-pitr-restore-" in item for item in call)
            )
            self.assertIn("none", restore_create)
            self.assertTrue(any(item.endswith(",readonly") for item in restore_create))
            self.assertTrue(any(call[:3] == ["docker", "rm", "-f"] for call in runner.calls))
            self.assertTrue(report["pre_target_data_present"])
            self.assertTrue(report["post_target_data_absent"])

    def test_profile_stop_preserves_named_volumes_and_container(self):
        class FakeRunner:
            def __init__(self):
                self.calls = []

            def run(self, argv, *, timeout=30):
                argv = list(argv)
                self.calls.append(argv)
                if argv[:3] == ["docker", "container", "inspect"]:
                    return "{}"
                if argv[:3] == ["docker", "inspect", "--format"]:
                    return "true"
                if argv[:2] == ["docker", "stop"]:
                    return PITR_PROFILE_CONTAINER
                return ""

        runner = FakeRunner()
        report = PitrProfileAdapter(runner=runner, root=Path("/tmp/pitr-test")).profile_stop()
        self.assertEqual(report["status"], "STOPPED")
        self.assertIn("data_volume_preserved", report)
        self.assertFalse(any(call[:2] == ["docker", "rm"] for call in runner.calls))
        self.assertFalse(any(call[:2] == ["docker", "volume", "rm"] for call in runner.calls))

    def test_archive_helper_copies_a_wal_segment(self):
        repo = Path(__file__).resolve().parents[1]
        helper = repo / "deploy/phase10/pitr-archive-wal.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.wal"
            archive = root / "archive"
            source.write_bytes(b"wal-segment-content")
            result = subprocess.run(
                ["sh", str(helper), str(source), "00000005000000000000000A"],
                env={**os.environ, "PHASE10_WAL_ARCHIVE_DIR": str(archive)},
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((archive / "00000005000000000000000A").read_bytes(), b"wal-segment-content")

    def test_archive_helper_is_idempotent_for_identical_wal(self):
        repo = Path(__file__).resolve().parents[1]
        helper = repo / "deploy/phase10/pitr-archive-wal.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.wal"
            archive = root / "archive"
            source.write_bytes(b"same-wal")
            env = {**os.environ, "PHASE10_WAL_ARCHIVE_DIR": str(archive)}
            args = ["sh", str(helper), str(source), "00000005000000000000000A"]
            self.assertEqual(subprocess.run(args, env=env, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(args, env=env, capture_output=True).returncode, 0)

    def test_archive_helper_refuses_to_overwrite_different_wal_bytes(self):
        repo = Path(__file__).resolve().parents[1]
        helper = repo / "deploy/phase10/pitr-archive-wal.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.wal"
            archive = root / "archive"
            source.write_bytes(b"original-wal")
            env = {**os.environ, "PHASE10_WAL_ARCHIVE_DIR": str(archive)}
            args = ["sh", str(helper), str(source), "00000005000000000000000A"]
            self.assertEqual(subprocess.run(args, env=env, capture_output=True).returncode, 0)
            source.write_bytes(b"conflicting-wal")
            conflict = subprocess.run(args, env=env, capture_output=True)
            self.assertNotEqual(conflict.returncode, 0)
            self.assertEqual((archive / "00000005000000000000000A").read_bytes(), b"original-wal")

    def test_archive_helper_rejects_unsafe_filename(self):
        repo = Path(__file__).resolve().parents[1]
        helper = repo / "deploy/phase10/pitr-archive-wal.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.wal"
            source.write_bytes(b"wal")
            result = subprocess.run(
                ["sh", str(helper), str(source), "../escape"],
                env={**os.environ, "PHASE10_WAL_ARCHIVE_DIR": str(root / "archive")},
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()

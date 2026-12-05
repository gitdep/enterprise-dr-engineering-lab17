"""Isolated PostgreSQL 18 WAL archiving and time-targeted PITR acceptance.

The profile is seeded from an already verified Phase 10 physical backup. It
never mounts or connects to the live Phase 7.3 PostgreSQL/Kafka services.
"""
from __future__ import annotations

import json
import re
import shlex
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .postgres import POSTGRES_TOOLS_IMAGE, PostgresLabAdapter, _read_env
from .runner import CommandError, Runner, SubprocessRunner

PITR_PROFILE_CONTAINER = "dr-production-phase10-pitr-source"
PITR_DATA_VOLUME = "dr-production-phase10-pitr-data"
PITR_ARCHIVE_VOLUME = "dr-production-phase10-pitr-wal-archive"
PITR_PORT = "55432"
PITR_HBA_NAME = "phase10-pitr-pg_hba.conf"
PITR_ARCHIVE_COMMAND = '/usr/local/bin/phase10-pitr-archive-wal %p %f'


def build_pitr_acceptance_report(
    *,
    run_id: str,
    target_time: str,
    expected_markers: list[str],
    observed_markers: list[str],
    source_system_identifier: str,
    restored_system_identifier: str,
    is_in_recovery: bool,
    archived_segment: str,
    archive_stats: dict[str, Any],
) -> dict[str, Any]:
    blockers: list[str] = []
    if observed_markers != expected_markers:
        blockers.append(
            "restored marker set does not match the requested PITR boundary: "
            f"expected={expected_markers!r}, observed={observed_markers!r}"
        )
    if source_system_identifier != restored_system_identifier:
        blockers.append("restored system identifier does not match the PITR source cluster")
    if is_in_recovery:
        blockers.append("restored instance did not finish targeted recovery/promotion")
    if not re.fullmatch(r"[0-9A-F]{24}", archived_segment):
        blockers.append("archived WAL segment name is invalid")
    if int(archive_stats.get("archived_count", 0)) < 1:
        blockers.append("PostgreSQL archiver reports no successfully archived WAL segments")
    if int(archive_stats.get("failed_count", 0)) > 0:
        blockers.append("PostgreSQL archiver reports one or more WAL archive failures")
    return {
        "status": "PASS" if not blockers else "FAIL",
        "run_id": run_id,
        "recovery_target_time_utc": target_time,
        "recovery_target_inclusive": True,
        "recovery_target_action": "promote",
        "expected_markers": expected_markers,
        "observed_markers": observed_markers,
        "pre_target_data_present": "BEFORE_TARGET" in observed_markers,
        "post_target_data_absent": "AFTER_TARGET" not in observed_markers,
        "source_system_identifier": source_system_identifier,
        "restored_system_identifier": restored_system_identifier,
        "system_identifier_matches": source_system_identifier == restored_system_identifier,
        "is_in_recovery": is_in_recovery,
        "archived_wal_segment": archived_segment,
        "archive_stats": archive_stats,
        "archive_volume": PITR_ARCHIVE_VOLUME,
        "network": "none",
        "blockers": blockers,
        "scope": "time-targeted PITR on an isolated clone seeded from the verified Phase 10.2A backup",
    }


class PitrProfileAdapter:
    def __init__(
        self,
        runner: Runner | None = None,
        *,
        root: Path,
        ready_timeout: int = 90,
        poll_interval: float = 2.0,
    ):
        self.root = Path(root).expanduser().resolve()
        self.runner = runner or SubprocessRunner(self.root)
        self.ready_timeout = ready_timeout
        self.poll_interval = poll_interval
        self.profile_root = self.root / ".dr-phase10" / "pitr"
        self.profile_report = self.profile_root / "profile.json"
        self.tools = PostgresLabAdapter(runner=self.runner, root=self.root)
        env = _read_env(self.root / "deploy/postgres/.env")
        self.user = env.get("POSTGRES_USER", "dr_admin")
        self.database = env.get("POSTGRES_DB", "dr_lab")

    def _exec(self, *args: str, timeout: int = 60, user: str | None = None) -> str:
        argv = ["docker", "exec"]
        if user:
            argv += ["--user", user]
        argv += [PITR_PROFILE_CONTAINER, *args]
        return self.runner.run(argv, timeout=timeout)

    def _psql(self, sql: str, *, timeout: int = 60) -> str:
        return self._exec(
            "psql", "-X", "-v", "ON_ERROR_STOP=1", "-h", "/tmp", "-p", PITR_PORT,
            "-U", self.user, "-d", self.database, "-Atqc", sql,
            timeout=timeout, user="postgres",
        ).strip()

    def _wait_source_ready(self) -> None:
        deadline = time.monotonic() + self.ready_timeout
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                self._exec(
                    "pg_isready", "-h", "/tmp", "-p", PITR_PORT,
                    "-U", self.user, "-d", self.database, timeout=10,
                )
                return
            except Exception as exc:  # bounded readiness retry
                last_error = exc
                time.sleep(self.poll_interval)
        logs = ""
        try:
            logs = self.runner.run(["docker", "logs", "--tail", "100", PITR_PROFILE_CONTAINER], timeout=30)
        except Exception as exc:
            logs = f"could not read profile container logs: {exc}"
        raise RuntimeError(f"PITR profile PostgreSQL did not become ready: {last_error}\n{logs}")

    def _container_exists(self, name: str) -> bool:
        try:
            self.runner.run(["docker", "container", "inspect", name], timeout=20)
            return True
        except CommandError as exc:
            if exc.returncode == 1:
                return False
            raise

    def _volume_exists(self, name: str) -> bool:
        try:
            self.runner.run(["docker", "volume", "inspect", name], timeout=20)
            return True
        except CommandError as exc:
            if exc.returncode == 1:
                return False
            raise

    def profile_create(self, backup_directory: Path) -> dict[str, Any]:
        """Create an isolated, persistent PITR source clone from an existing backup."""
        backup = Path(backup_directory).expanduser().resolve()
        if not backup.is_dir() or not (backup / "backup_manifest").is_file():
            raise ValueError("backup directory must contain a PostgreSQL backup_manifest")
        metadata_path = backup.parent / "backup-report.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
        expected_system_identifier = str(metadata.get("system_identifier") or "")
        if not expected_system_identifier:
            raise ValueError(
                "backup-report.json with a system_identifier is required; "
                "use the verified Phase 10.2A backup directory"
            )

        if self._container_exists(PITR_PROFILE_CONTAINER):
            raise RuntimeError(
                f"PITR profile container already exists: {PITR_PROFILE_CONTAINER}; "
                "use pitr-profile-status or pitr-profile-start instead of recreating it"
            )
        existing_volumes = [name for name in (PITR_DATA_VOLUME, PITR_ARCHIVE_VOLUME) if self._volume_exists(name)]
        if existing_volumes:
            raise RuntimeError(
                "PITR profile volumes already exist and may contain evidence: "
                + ", ".join(existing_volumes)
                + ". Refusing to reuse or overwrite them automatically."
            )

        self.tools._ensure_tools_image()
        self.profile_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.profile_root.chmod(0o700)
        self.runner.run(["docker", "volume", "create", PITR_DATA_VOLUME], timeout=30)
        self.runner.run(["docker", "volume", "create", PITR_ARCHIVE_VOLUME], timeout=30)

        seed_name = "dr-phase10-pitr-seed-" + uuid.uuid4().hex[:10]
        seed_created = False
        try:
            self.runner.run([
                "docker", "create", "--name", seed_name, "--network", "none",
                "--mount", f"type=volume,src={PITR_DATA_VOLUME},dst=/pitr-data",
                "--mount", f"type=volume,src={PITR_ARCHIVE_VOLUME},dst=/wal-archive",
                "--entrypoint", "sh", POSTGRES_TOOLS_IMAGE, "-c", "while :; do sleep 3600; done",
            ], timeout=60)
            seed_created = True
            self.runner.run(["docker", "start", seed_name], timeout=30)
            self.runner.run(["docker", "cp", str(backup) + "/.", f"{seed_name}:/pitr-data/"], timeout=900)
            self.runner.run([
                "docker", "exec", "--user", "0", seed_name, "sh", "-lc",
                "chown -R postgres:postgres /pitr-data /wal-archive "
                "&& chmod 700 /pitr-data /wal-archive",
            ], timeout=300)
            self.runner.run([
                "docker", "exec", "--user", "postgres", seed_name,
                "pg_verifybackup", "/pitr-data",
            ], timeout=900)
            # The original Phase 10.2A backup contains a copied .pgpass. Remove
            # it only from this isolated clone after verification; keep source backup intact.
            self.runner.run([
                "docker", "exec", "--user", "0", seed_name,
                "sh", "-lc", "rm -f /pitr-data/.pgpass",
            ], timeout=30)
            hba = (
                "local all all trust\n"
                "host all all 127.0.0.1/32 trust\n"
                "host replication all 127.0.0.1/32 trust\n"
            )
            write_hba = "cat > /pitr-data/" + PITR_HBA_NAME + " <<'EOF'\n" + hba + "EOF\n"
            write_hba += (
                "chown postgres:postgres /pitr-data/" + PITR_HBA_NAME + " && "
                "chmod 0600 /pitr-data/" + PITR_HBA_NAME
            )
            self.runner.run([
                "docker", "exec", "--user", "0", seed_name, "sh", "-lc", write_hba,
            ], timeout=30)
        finally:
            if seed_created:
                try:
                    self.runner.run(["docker", "rm", "-f", seed_name], timeout=60)
                except Exception:
                    pass

        create_source = [
            "docker", "create", "--name", PITR_PROFILE_CONTAINER,
            "--network", "none", "--restart", "unless-stopped",
            "--mount", f"type=volume,src={PITR_DATA_VOLUME},dst=/pitr-data",
            "--mount", f"type=volume,src={PITR_ARCHIVE_VOLUME},dst=/wal-archive",
            "--entrypoint", "postgres", POSTGRES_TOOLS_IMAGE,
            "-D", "/pitr-data",
            "-c", "wal_level=replica",
            "-c", "archive_mode=on",
            "-c", "archive_timeout=15s",
            "-c", "max_wal_senders=4",
            "-c", f"archive_command={PITR_ARCHIVE_COMMAND}",
            # Bind only loopback: pg_basebackup uses TCP locally, while the
            # Docker container remains --network none and exposes no host port.
            "-c", "listen_addresses=127.0.0.1",
            "-c", "unix_socket_directories=/tmp",
            "-c", f"port={PITR_PORT}",
            "-c", f"hba_file=/pitr-data/{PITR_HBA_NAME}",
        ]
        self.runner.run(create_source, timeout=60)
        self.runner.run(["docker", "start", PITR_PROFILE_CONTAINER], timeout=60)
        self._wait_source_ready()
        config = self._psql(
            "SELECT current_database() || '|' || pg_is_in_recovery()::text || '|' || "
            "current_setting('archive_mode') || '|' || current_setting('wal_level') || '|' || "
            "(SELECT system_identifier::text FROM pg_control_system()) || '|' || "
            "current_setting('archive_command')"
        )
        fields = config.split("|")
        if len(fields) != 6:
            raise RuntimeError(f"unexpected PITR profile configuration response: {config!r}")
        if (
            fields[2] != "on" or fields[3] not in {"replica", "logical"}
            or fields[1] != "false" or fields[5] != PITR_ARCHIVE_COMMAND
        ):
            raise RuntimeError(f"isolated PITR profile did not start with the expected WAL archive configuration: {config!r}")
        if expected_system_identifier and fields[4] != expected_system_identifier:
            raise RuntimeError("PITR seed system identifier does not match the original backup metadata")

        report = {
            "status": "PASS",
            "container": PITR_PROFILE_CONTAINER,
            "data_volume": PITR_DATA_VOLUME,
            "wal_archive_volume": PITR_ARCHIVE_VOLUME,
            "network": "none",
            "source_database": fields[0],
            "is_in_recovery": fields[1] == "true",
            "archive_mode": fields[2],
            "wal_level": fields[3],
            "system_identifier": fields[4],
            "archive_command": fields[5],
            "seed_backup_path": str(backup),
            "seed_backup_system_identifier": expected_system_identifier or None,
            "seed_backup_verified": True,
            "seed_copy_pgpass_removed": True,
            "phase7_runtime_mutated": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "note": "Persistent isolated clone of the verified Phase 10.2A backup; no live Phase 7.3 service or volume is attached.",
        }
        self.profile_report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return report

    def profile_status(self) -> dict[str, Any]:
        if not self._container_exists(PITR_PROFILE_CONTAINER):
            return {
                "status": "NOT_CREATED", "container": PITR_PROFILE_CONTAINER,
                "data_volume": PITR_DATA_VOLUME, "wal_archive_volume": PITR_ARCHIVE_VOLUME,
            }
        running = self.runner.run([
            "docker", "inspect", "--format", "{{.State.Running}}", PITR_PROFILE_CONTAINER,
        ], timeout=20).strip().lower() == "true"
        if not running:
            return {
                "status": "STOPPED", "container": PITR_PROFILE_CONTAINER,
                "data_volume": PITR_DATA_VOLUME, "wal_archive_volume": PITR_ARCHIVE_VOLUME,
                "volumes_preserved": True,
            }
        self._wait_source_ready()
        raw = self._psql(
            "SELECT current_database() || '|' || pg_is_in_recovery()::text || '|' || "
            "current_setting('archive_mode') || '|' || current_setting('wal_level') || '|' || "
            "(SELECT system_identifier::text FROM pg_control_system()) || '|' || "
            "current_setting('archive_command') || '|' || "
            "(SELECT archived_count::text || '|' || failed_count::text || '|' || "
            "COALESCE(last_archived_wal, '') FROM pg_stat_archiver)"
        )
        fields = raw.split("|")
        if len(fields) != 9:
            raise RuntimeError(f"unexpected PITR profile status response: {raw!r}")
        healthy = (
            fields[1] == "false" and fields[2] == "on"
            and fields[3] in {"replica", "logical"}
            and fields[5] == PITR_ARCHIVE_COMMAND and int(fields[7]) == 0
        )
        return {
            "status": "PASS" if healthy else "BLOCKED",
            "container": PITR_PROFILE_CONTAINER,
            "running": True,
            "data_volume": PITR_DATA_VOLUME,
            "wal_archive_volume": PITR_ARCHIVE_VOLUME,
            "database": fields[0],
            "is_in_recovery": fields[1] == "true",
            "archive_mode": fields[2],
            "wal_level": fields[3],
            "system_identifier": fields[4],
            "archive_command": fields[5],
            "archived_count": int(fields[6]),
            "archive_failed_count": int(fields[7]),
            "last_archived_wal": fields[8] or None,
            "network": "none",
            "phase7_runtime_mutated": False,
        }

    def profile_start(self) -> dict[str, Any]:
        if not self._container_exists(PITR_PROFILE_CONTAINER):
            raise RuntimeError("PITR profile is not created; run pitr-profile-create --backup-dir first")
        self.runner.run(["docker", "start", PITR_PROFILE_CONTAINER], timeout=60)
        self._wait_source_ready()
        return self.profile_status()

    def profile_stop(self) -> dict[str, Any]:
        if not self._container_exists(PITR_PROFILE_CONTAINER):
            return {"status": "NOT_CREATED", "container": PITR_PROFILE_CONTAINER}
        running = self.runner.run([
            "docker", "inspect", "--format", "{{.State.Running}}", PITR_PROFILE_CONTAINER,
        ], timeout=20).strip().lower() == "true"
        if running:
            self.runner.run(["docker", "stop", PITR_PROFILE_CONTAINER], timeout=120)
        return {
            "status": "STOPPED",
            "container": PITR_PROFILE_CONTAINER,
            "data_volume_preserved": PITR_DATA_VOLUME,
            "wal_archive_volume_preserved": PITR_ARCHIVE_VOLUME,
            "note": "Only the dedicated PITR profile container is stopped; volumes and Phase 7.3 runtime are untouched.",
        }

    def run_acceptance(self) -> dict[str, Any]:
        status = self.profile_status()
        if status.get("status") != "PASS":
            raise RuntimeError("isolated PITR profile must be created and running first")

        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        run_dir = self.profile_root / "runs" / run_id
        backup_dir = run_dir / "basebackup"
        run_dir.mkdir(parents=True, mode=0o700)
        backup_dir.mkdir(mode=0o700)
        remote_backup = f"/tmp/phase10-pitr-basebackup-{run_id}"
        source_container_id = self.runner.run([
            "docker", "inspect", "--format", "{{.Id}}", PITR_PROFILE_CONTAINER,
        ], timeout=20).strip()
        if not source_container_id:
            raise RuntimeError("cannot resolve isolated PITR source container ID")

        create_probe = (
            "CREATE TABLE IF NOT EXISTS public.phase10_pitr_probe ("
            "run_id text NOT NULL, marker text NOT NULL, "
            "created_at timestamptz NOT NULL DEFAULT clock_timestamp(), "
            "PRIMARY KEY (run_id, marker))"
        )
        self._psql(create_probe)
        run_literal = run_id.replace("'", "''")
        self._psql(
            "INSERT INTO public.phase10_pitr_probe(run_id, marker) "
            f"VALUES ('{run_literal}', 'BASELINE') ON CONFLICT DO NOTHING"
        )

        source_system_identifier = self._psql(
            "SELECT system_identifier::text FROM pg_control_system()"
        ).strip()
        backup_shell = (
            "set -eu; umask 077; "
            f"test ! -e {shlex.quote(remote_backup)}; "
            f"mkdir {shlex.quote(remote_backup)}; "
            f"pg_basebackup --host=127.0.0.1 --port={PITR_PORT} --username={shlex.quote(self.user)} "
            f"--pgdata={shlex.quote(remote_backup)} --format=plain --wal-method=stream "
            "--checkpoint=spread --no-password --verbose; "
            # `sh -lc` may reset PATH in Debian's login shell. Use the versioned
            # PostgreSQL binary path rather than relying on the container ENV.
            f"/usr/lib/postgresql/18/bin/pg_verifybackup {shlex.quote(remote_backup)}"
        )
        try:
            self._exec("sh", "-lc", backup_shell, timeout=1800)
            self.runner.run([
                "docker", "cp", f"{source_container_id}:{remote_backup}/.", str(backup_dir),
            ], timeout=900)
            if not (backup_dir / "backup_manifest").is_file():
                raise RuntimeError("PITR profile pg_basebackup did not produce a host backup_manifest")
            backup_metadata = {
                "run_id": run_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source_container": PITR_PROFILE_CONTAINER,
                "source_system_identifier": source_system_identifier,
                "backup_path": str(backup_dir),
                "verified_by_pg_verifybackup": True,
                "wal_method": "stream",
                "phase7_runtime_mutated": False,
            }
            (run_dir / "basebackup-report.json").write_text(
                json.dumps(backup_metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        finally:
            try:
                self._exec("sh", "-lc", f"rm -rf -- {shlex.quote(remote_backup)}", timeout=60)
            except Exception:
                pass

        # Commit one marker before the target, capture a UTC timestamp between
        # commits, then commit a marker that must be absent after targeted recovery.
        self._psql(
            "INSERT INTO public.phase10_pitr_probe(run_id, marker) "
            f"VALUES ('{run_literal}', 'BEFORE_TARGET')"
        )
        target_time = self._psql(
            "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', "
            "'YYYY-MM-DD HH24:MI:SS.US') || '+00:00'"
        ).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}\+00:00", target_time):
            raise RuntimeError(f"unexpected PostgreSQL UTC target timestamp: {target_time!r}")
        time.sleep(2)
        self._psql(
            "INSERT INTO public.phase10_pitr_probe(run_id, marker) "
            f"VALUES ('{run_literal}', 'AFTER_TARGET')"
        )
        archived_segment = self._psql(
            "SELECT pg_walfile_name(pg_current_wal_flush_lsn() - 1)"
        ).strip()
        if not re.fullmatch(r"[0-9A-F]{24}", archived_segment):
            raise RuntimeError(f"unexpected WAL segment name: {archived_segment!r}")
        self._psql("SELECT pg_switch_wal()")

        deadline = time.monotonic() + 120
        archive_ready = False
        last_archiver_stats = ""
        while time.monotonic() < deadline:
            try:
                self._exec("test", "-s", f"/wal-archive/{archived_segment}", timeout=10)
                archive_ready = True
                break
            except Exception:
                try:
                    last_archiver_stats = self._psql(
                        "SELECT archived_count::text || '|' || failed_count::text || '|' || "
                        "COALESCE(last_archived_wal, '') FROM pg_stat_archiver"
                    )
                except Exception as exc:
                    last_archiver_stats = str(exc)
                time.sleep(self.poll_interval)
        if not archive_ready:
            raise RuntimeError(
                f"WAL segment {archived_segment} was not present in archive after 120s; "
                f"pg_stat_archiver={last_archiver_stats}"
            )
        archiver_fields = self._psql(
            "SELECT archived_count::text || '|' || failed_count::text || '|' || "
            "COALESCE(last_archived_wal, '') FROM pg_stat_archiver"
        ).split("|")
        if len(archiver_fields) != 3:
            raise RuntimeError(f"unexpected pg_stat_archiver response: {archiver_fields!r}")
        archive_stats = {
            "archived_count": int(archiver_fields[0]),
            "failed_count": int(archiver_fields[1]),
            "last_archived_wal": archiver_fields[2] or None,
        }

        restore_container = "dr-phase10-pitr-restore-" + uuid.uuid4().hex[:12]
        restore_created = False
        try:
            self.runner.run([
                "docker", "create", "--name", restore_container, "--network", "none",
                "--mount", f"type=volume,src={PITR_ARCHIVE_VOLUME},dst=/wal-archive,readonly",
                "--entrypoint", "sh", POSTGRES_TOOLS_IMAGE, "-c", "while :; do sleep 3600; done",
            ], timeout=60)
            restore_created = True
            self.runner.run(["docker", "start", restore_container], timeout=30)
            self.runner.run([
                "docker", "exec", restore_container, "mkdir", "-p", "/tmp/phase10-pitr-data",
            ], timeout=30)
            self.runner.run([
                "docker", "cp", str(backup_dir) + "/.", f"{restore_container}:/tmp/phase10-pitr-data/",
            ], timeout=900)
            self.runner.run([
                "docker", "exec", "--user", "0", restore_container, "sh", "-lc",
                "chown -R postgres:postgres /tmp/phase10-pitr-data && chmod 700 /tmp/phase10-pitr-data "
                "&& printf 'local all all trust\\n' > /tmp/phase10-pitr-pg_hba.conf "
                "&& chown postgres:postgres /tmp/phase10-pitr-pg_hba.conf "
                "&& chmod 0600 /tmp/phase10-pitr-pg_hba.conf",
            ], timeout=120)
            self.runner.run([
                "docker", "exec", "--user", "postgres", restore_container,
                "/usr/lib/postgresql/18/bin/pg_verifybackup", "/tmp/phase10-pitr-data",
            ], timeout=900)

            recovery_config = (
                "restore_command = 'cp /wal-archive/%f %p'\n"
                f"recovery_target_time = '{target_time}'\n"
                "recovery_target_inclusive = true\n"
                "recovery_target_timeline = 'latest'\n"
                "recovery_target_action = 'promote'\n"
                "listen_addresses = ''\n"
                "unix_socket_directories = '/tmp'\n"
                "port = 55434\n"
                "hba_file = '/tmp/phase10-pitr-pg_hba.conf'\n"
            )
            write_config = (
                "cat >> /tmp/phase10-pitr-data/postgresql.auto.conf <<'EOF'\n"
                + recovery_config + "EOF\n"
                "touch /tmp/phase10-pitr-data/recovery.signal\n"
                "chown postgres:postgres /tmp/phase10-pitr-data/recovery.signal "
                "/tmp/phase10-pitr-data/postgresql.auto.conf\n"
            )
            self.runner.run([
                "docker", "exec", "--user", "0", restore_container, "sh", "-lc", write_config,
            ], timeout=30)
            try:
                self.runner.run([
                    "docker", "exec", "--user", "postgres", restore_container,
                    "pg_ctl", "-D", "/tmp/phase10-pitr-data", "-l", "/tmp/phase10-pitr-startup.log",
                    "-o", "-c listen_addresses='' -c unix_socket_directories=/tmp -c port=55434 -c hba_file=/tmp/phase10-pitr-pg_hba.conf",
                    "-w", "start",
                ], timeout=600)
            except Exception as exc:
                try:
                    startup_log = self.runner.run([
                        "docker", "exec", restore_container, "sh", "-lc",
                        "cat /tmp/phase10-pitr-startup.log 2>/dev/null || true",
                    ], timeout=30)
                except Exception as log_exc:
                    startup_log = f"could not read PostgreSQL PITR startup log: {log_exc}"
                raise RuntimeError(
                    "time-targeted PostgreSQL recovery failed; startup log follows:\n"
                    f"{startup_log or '(empty)'}"
                ) from exc

            identity = self.runner.run([
                "docker", "exec", "--user", "postgres", restore_container,
                "psql", "-X", "-h", "/tmp", "-p", "55434", "-U", self.user,
                "-d", self.database, "-Atqc",
                "SELECT current_database() || '|' || pg_is_in_recovery()::text || '|' || "
                "(SELECT system_identifier::text FROM pg_control_system())",
            ], timeout=60).strip().split("|")
            if len(identity) != 3:
                raise RuntimeError(f"unexpected PITR restored identity response: {identity!r}")
            marker_raw = self.runner.run([
                "docker", "exec", "--user", "postgres", restore_container,
                "psql", "-X", "-h", "/tmp", "-p", "55434", "-U", self.user,
                "-d", self.database, "-Atqc",
                "SELECT COALESCE(string_agg(marker, ',' ORDER BY marker), '') "
                f"FROM public.phase10_pitr_probe WHERE run_id='{run_literal}'",
            ], timeout=60).strip()
            observed_markers = marker_raw.split(",") if marker_raw else []
            expected_markers = ["BASELINE", "BEFORE_TARGET"]
            report = build_pitr_acceptance_report(
                run_id=run_id,
                target_time=target_time,
                expected_markers=expected_markers,
                observed_markers=observed_markers,
                source_system_identifier=source_system_identifier,
                restored_system_identifier=identity[2],
                is_in_recovery=(identity[1] == "true"),
                archived_segment=archived_segment,
                archive_stats=archive_stats,
            )
            report.update({
                "database": identity[0],
                "backup_path": str(backup_dir),
                "backup_verified_with_pg_verifybackup": True,
                "restore_container": restore_container,
                "network": "none",
                "restore_command": "cp /wal-archive/%f %p",
                "wal_archive_read_only_in_restore": True,
                "source_profile_container": PITR_PROFILE_CONTAINER,
                "source_profile_volumes_preserved": True,
                "phase7_runtime_mutated": False,
            })
            output = run_dir / "pitr-acceptance.json"
            output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            report["report_path"] = str(output)
            return report
        finally:
            if restore_created:
                try:
                    self.runner.run(["docker", "rm", "-f", restore_container], timeout=60)
                except Exception:
                    pass

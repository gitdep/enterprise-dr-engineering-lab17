"""Read-only PostgreSQL recovery evidence plus isolated backup/restore smoke tests."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .runner import Runner, SubprocessRunner

ROOT = Path(__file__).resolve().parents[2]
POSTGRES_COMPOSE = ROOT / "deploy/postgres/compose.yaml"
POSTGRES_ENV = ROOT / "deploy/postgres/.env"
POSTGRES_IMAGE = "enterprise-dr-postgres:18.7-lab"
POSTGRES_TOOLS_IMAGE = "dr-production-phase10-postgres-tools:18.7-lab"
POSTGRES_TOOLS_DOCKERFILE = Path("deploy/phase10/Dockerfile.postgres-tools")


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def lsn_to_int(value: str | None) -> int | None:
    if not value:
        return None
    match = re.fullmatch(r"([0-9A-Fa-f]+)/([0-9A-Fa-f]+)", value.strip())
    if not match:
        raise ValueError(f"invalid PostgreSQL LSN: {value!r}")
    return (int(match.group(1), 16) << 32) | int(match.group(2), 16)


@dataclass(frozen=True)
class PostgresRegionEvidence:
    region: str
    running: bool
    role: str | None = None
    system_identifier: str | None = None
    timeline_id: int | None = None
    current_lsn: str | None = None
    receive_lsn: str | None = None
    replay_lsn: str | None = None
    active_transactions: int | None = None
    streaming_replication_clients: int | None = None
    wal_receiver_status: str | None = None
    wal_level: str | None = None
    archive_mode: str | None = None
    archive_command_configured: bool | None = None
    last_replay_at: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PostgresPairReport:
    checked_at: str
    running_services: tuple[str, ...]
    regions: dict[str, PostgresRegionEvidence]
    primary_region: str | None
    standby_region: str | None
    wal_lag_bytes: int | None
    same_system_identifier: bool | None
    exactly_one_primary_and_standby: bool
    status: str
    blockers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "checked_at": self.checked_at,
            "running_services": list(self.running_services),
            "regions": {key: value.to_dict() for key, value in self.regions.items()},
            "primary_region": self.primary_region,
            "standby_region": self.standby_region,
            "wal_lag_bytes": self.wal_lag_bytes,
            "same_system_identifier": self.same_system_identifier,
            "exactly_one_primary_and_standby": self.exactly_one_primary_and_standby,
            "status": self.status,
            "blockers": list(self.blockers),
        }


class PostgresLabAdapter:
    def __init__(self, runner: Runner | None = None, *, root: Path = ROOT):
        self.root = Path(root)
        self.compose_file = self.root / "deploy/postgres/compose.yaml"
        self.env_file = self.root / "deploy/postgres/.env"
        self.env = _read_env(self.env_file)
        self.user = self.env.get("POSTGRES_USER", "dr_admin")
        self.database = self.env.get("POSTGRES_DB", "dr_lab")
        self.replication_user = self.env.get("REPLICATION_USER", "dr_repl")
        self.runner = runner or SubprocessRunner(self.root)

    def _compose(self, *args: str, timeout: int = 30) -> str:
        argv = ["docker", "compose"]
        if self.env_file.exists():
            argv += ["--env-file", str(self.env_file)]
        argv += ["-f", str(self.compose_file), *args]
        return self.runner.run(argv, timeout=timeout)

    def running_services(self) -> tuple[str, ...]:
        output = self._compose("ps", "--status", "running", "--services")
        return tuple(sorted(set(output.split())))

    def query(self, region: str, sql: str, *, timeout: int = 25) -> str:
        region = region.upper()
        if region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        service = f"pg-{region.lower()}"
        return self._compose(
            "exec", "-T", service, "psql", "-X", "-v", "ON_ERROR_STOP=1",
            "-U", self.user, "-d", self.database, "-Atqc", sql, timeout=timeout,
        ).strip()

    def inspect_region(self, region: str, services: tuple[str, ...] | None = None) -> PostgresRegionEvidence:
        region = region.upper()
        if region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        services = services if services is not None else self.running_services()
        if f"pg-{region.lower()}" not in services:
            return PostgresRegionEvidence(region=region, running=False, error="PostgreSQL service is not running")
        sql = """
SELECT
  CASE WHEN pg_is_in_recovery() THEN 'standby' ELSE 'primary' END,
  (SELECT system_identifier::text FROM pg_control_system()),
  (SELECT timeline_id::text FROM pg_control_checkpoint()),
  COALESCE((CASE WHEN pg_is_in_recovery() THEN pg_last_wal_replay_lsn()
                 ELSE pg_current_wal_flush_lsn() END)::text, ''),
  COALESCE(pg_last_wal_receive_lsn()::text, ''),
  COALESCE(pg_last_wal_replay_lsn()::text, ''),
  (SELECT count(*)::text FROM pg_stat_activity
    WHERE datname=current_database() AND pid <> pg_backend_pid() AND xact_start IS NOT NULL),
  (SELECT count(*)::text FROM pg_stat_replication WHERE state='streaming'),
  COALESCE((SELECT status FROM pg_stat_wal_receiver LIMIT 1), ''),
  current_setting('wal_level'),
  current_setting('archive_mode'),
  CASE WHEN current_setting('archive_command') NOT IN ('', '(disabled)') THEN 'true' ELSE 'false' END,
  COALESCE(pg_last_xact_replay_timestamp()::text, '')
""".strip()
        try:
            fields = self.query(region, sql).split("|")
            if len(fields) != 13:
                raise RuntimeError(f"expected 13 PostgreSQL evidence fields, received {len(fields)}")
            return PostgresRegionEvidence(
                region=region, running=True, role=fields[0], system_identifier=fields[1],
                timeline_id=int(fields[2]), current_lsn=fields[3] or None,
                receive_lsn=fields[4] or None, replay_lsn=fields[5] or None,
                active_transactions=int(fields[6]), streaming_replication_clients=int(fields[7]),
                wal_receiver_status=fields[8] or None, wal_level=fields[9], archive_mode=fields[10],
                archive_command_configured=fields[11].lower() == "true", last_replay_at=fields[12] or None,
            )
        except Exception as exc:
            return PostgresRegionEvidence(region=region, running=True, error=str(exc))

    def inspect_pair(self) -> PostgresPairReport:
        services = self.running_services()
        regions = {r: self.inspect_region(r, services) for r in ("A", "B")}
        primaries = [r for r, e in regions.items() if e.role == "primary" and not e.error]
        standbys = [r for r, e in regions.items() if e.role == "standby" and not e.error]
        blockers: list[str] = []
        if len(primaries) != 1:
            blockers.append(f"expected exactly one PostgreSQL primary, observed {len(primaries)}")
        if len(standbys) != 1:
            blockers.append(f"expected exactly one PostgreSQL standby, observed {len(standbys)}")
        for region, evidence in regions.items():
            if evidence.error:
                blockers.append(f"Region {region}: {evidence.error}")
        primary = primaries[0] if len(primaries) == 1 else None
        standby = standbys[0] if len(standbys) == 1 else None
        same_system: bool | None = None
        lag: int | None = None
        if primary and standby:
            p = regions[primary]
            s = regions[standby]
            if p.system_identifier and s.system_identifier:
                same_system = p.system_identifier == s.system_identifier
                if not same_system:
                    blockers.append("PostgreSQL system identifiers differ; these are not the same physical replication lineage")
            try:
                p_lsn = lsn_to_int(p.current_lsn)
                s_lsn = lsn_to_int(s.replay_lsn)
                if p_lsn is not None and s_lsn is not None:
                    lag = p_lsn - s_lsn
                    if lag < 0:
                        blockers.append("standby replay LSN is ahead of primary flush LSN; timeline/observation conflict")
                        lag = None
                else:
                    blockers.append("primary flush LSN or standby replay LSN is missing")
            except ValueError as exc:
                blockers.append(str(exc))
            if p.streaming_replication_clients is not None and p.streaming_replication_clients < 1:
                blockers.append("primary reports no streaming replication client")
            if s.wal_receiver_status not in {"streaming", "catchup"}:
                blockers.append(f"standby WAL receiver is not streaming: {s.wal_receiver_status!r}")
        if not {"pg-a", "pg-b"}.issubset(set(services)):
            blockers.append("both pg-a and pg-b Compose services must be running for pair acceptance")
        return PostgresPairReport(
            checked_at=datetime.now(timezone.utc).isoformat(), running_services=services,
            regions=regions, primary_region=primary, standby_region=standby, wal_lag_bytes=lag,
            same_system_identifier=same_system,
            exactly_one_primary_and_standby=(len(primaries) == 1 and len(standbys) == 1),
            status="PASS" if not blockers else "BLOCKED", blockers=tuple(blockers),
        )

    def pitr_preflight(self) -> dict[str, Any]:
        pair = self.inspect_pair()
        blockers = list(pair.blockers)
        archive_regions: dict[str, dict[str, Any]] = {}
        for region, evidence in pair.regions.items():
            ready = bool(evidence.archive_mode in {"on", "always"} and evidence.archive_command_configured)
            archive_regions[region] = {
                "archive_mode": evidence.archive_mode,
                "archive_command_configured": evidence.archive_command_configured,
                "ready": ready,
            }
            if not ready:
                blockers.append(f"Region {region} does not have active WAL archiving configured")
        return {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "pitr_ready": not blockers,
            "status": "READY_FOR_PITR_DESIGN" if not blockers else "BLOCKED",
            "regions": archive_regions,
            "blockers": blockers,
            "note": "This is a preflight only; it does not configure archive_mode or perform a time-targeted restore.",
        }

    def _ensure_tools_image(self) -> None:
        dockerfile = self.root / POSTGRES_TOOLS_DOCKERFILE
        if not dockerfile.is_file():
            raise RuntimeError(f"Phase 10 PostgreSQL tools Dockerfile is missing: {dockerfile}")
        self.runner.run([
            "docker", "build", "--file", str(dockerfile),
            "--tag", POSTGRES_TOOLS_IMAGE, str(self.root),
        ], timeout=1200)

    def _verify_backup(self, backup_directory: Path) -> None:
        self.runner.run([
            "docker", "run", "--rm", "--network", "none", "--user", "0",
            "--entrypoint", "pg_verifybackup",
            "--mount", f"type=bind,source={backup_directory},target=/backup,readonly",
            POSTGRES_TOOLS_IMAGE, "/backup",
        ], timeout=900)

    @staticmethod
    def _basebackup_shell(service: str, replication_user: str, tmp_dir: str, passfile: str) -> str:
        """Build a shell command that creates a one-run, host-matched .pgpass file."""
        return (
            "set -eu; "
            f"test ! -e {shlex.quote(tmp_dir)}; "
            f"test ! -e {shlex.quote(passfile)}; "
            f"mkdir {shlex.quote(tmp_dir)}; "
            ': "${REPLICATION_PASSWORD:?REPLICATION_PASSWORD is required in the PostgreSQL container}"; '
            r"""escaped_password="$(printf '%s' "$REPLICATION_PASSWORD" | sed 's/\\/\\\\/g; s/:/\\:/g')"; """
            f"printf '%s:%s:%s:%s:%s\n' {shlex.quote(service)} 5432 replication "
            f"{shlex.quote(replication_user)} \"$escaped_password\" > {shlex.quote(passfile)}; "
            f"chmod 0600 {shlex.quote(passfile)}; "
            f"PGPASSFILE={shlex.quote(passfile)} pg_basebackup --host={shlex.quote(service)} "
            f"--port=5432 --username={shlex.quote(replication_user)} "
            f"--pgdata={shlex.quote(tmp_dir)} --format=plain --wal-method=stream "
            "--checkpoint=spread --no-password --verbose"
        )

    def create_base_backup(self, *, output_root: Path | None = None) -> dict[str, Any]:
        pair = self.inspect_pair()
        if pair.status != "PASS" or not pair.primary_region:
            raise RuntimeError("refusing base backup: PostgreSQL pair is not in a safe single-primary/single-standby state: " + "; ".join(pair.blockers))
        region = pair.primary_region
        service = f"pg-{region.lower()}"
        container_id = self._compose("ps", "-q", service).strip()
        if not container_id:
            raise RuntimeError(f"cannot resolve running container for {service}")

        # Build a separate verifier image; never rebuild/recreate the live A/B DB containers.
        self._ensure_tools_image()

        root = Path(output_root or (self.root / ".dr-phase10/backups")).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        run_dir = root / run_id
        backup_dir = run_dir / "basebackup"
        run_dir.mkdir(mode=0o700)
        backup_dir.mkdir(mode=0o700)
        tmp_dir = f"/tmp/dr-phase10-basebackup-{run_id}"
        passfile = f"/tmp/dr-phase10-pgpass-{run_id}"
        shell = self._basebackup_shell(service, self.replication_user, tmp_dir, passfile)
        manifest = backup_dir / "backup_manifest"
        try:
            self._compose("exec", "-T", service, "sh", "-lc", shell, timeout=1800)
            self.runner.run(["docker", "cp", f"{container_id}:{tmp_dir}/.", str(backup_dir)], timeout=600)
            if not manifest.is_file():
                raise RuntimeError("pg_basebackup completed but backup_manifest was not copied to the host")
            self._verify_backup(backup_dir)
            manifest_bytes = manifest.read_bytes()
            manifest_json = json.loads(manifest_bytes)
            report = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source_region": region,
                "source_container_id": container_id,
                "backup_path": str(backup_dir),
                "format": "plain",
                "wal_method": "stream",
                "verified_by_pg_verifybackup": True,
                "verification_image": POSTGRES_TOOLS_IMAGE,
                "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                "manifest_file_entries": len(manifest_json.get("Files", [])),
                "system_identifier": pair.regions[region].system_identifier,
                "source_timeline_id": pair.regions[region].timeline_id,
                "primary_lsn_at_preflight": pair.regions[region].current_lsn,
                "pitr_capability": "base-backup restore only; time-targeted PITR requires archived WAL",
            }
            (run_dir / "backup-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            return report
        except Exception:
            # Remove only this invocation's incomplete host directory. Keep any
            # manifest-bearing backup for inspection if verification itself failed.
            if not manifest.exists():
                shutil.rmtree(run_dir, ignore_errors=True)
            raise
        finally:
            # Both paths are unique, generated children of /tmp; never user supplied.
            try:
                cleanup = (
                    f"if [ -d {shlex.quote(tmp_dir)} ]; then rm -r -- {shlex.quote(tmp_dir)}; fi; "
                    f"rm -f -- {shlex.quote(passfile)}"
                )
                self._compose("exec", "-T", service, "sh", "-lc", cleanup, timeout=30)
            except Exception:
                pass

    def restore_smoke(self, backup_directory: Path) -> dict[str, Any]:
        backup = Path(backup_directory).expanduser().resolve()
        manifest = backup / "backup_manifest"
        if not backup.is_dir() or not manifest.is_file():
            raise ValueError("backup directory must contain a PostgreSQL backup_manifest")
        self._ensure_tools_image()
        container_name = "dr-phase10-restore-" + uuid.uuid4().hex[:12]
        create_argv = [
            "docker", "create", "--name", container_name, "--network", "none",
            "--entrypoint", "sh", POSTGRES_TOOLS_IMAGE, "-c", "while :; do sleep 3600; done",
        ]
        created = False
        try:
            self.runner.run(create_argv, timeout=60)
            created = True
            self.runner.run(["docker", "start", container_name], timeout=30)
            self.runner.run(["docker", "exec", container_name, "mkdir", "-p", "/tmp/phase10-data"], timeout=30)
            self.runner.run(["docker", "cp", str(backup) + "/.", f"{container_name}:/tmp/phase10-data/"], timeout=600)
            self.runner.run([
                "docker", "exec", "--user", "0", container_name, "sh", "-lc",
                "chown -R postgres:postgres /tmp/phase10-data && chmod 700 /tmp/phase10-data && printf 'local all all trust\\n' > /tmp/phase10-pg_hba.conf && chown postgres:postgres /tmp/phase10-pg_hba.conf && chmod 644 /tmp/phase10-pg_hba.conf",
            ], timeout=120)
            self.runner.run([
                "docker", "exec", "--user", "postgres", container_name,
                "pg_verifybackup", "/tmp/phase10-data",
            ], timeout=600)
            try:
                self.runner.run([
                    "docker", "exec", "--user", "postgres", container_name,
                    "pg_ctl", "-D", "/tmp/phase10-data",
                    "-l", "/tmp/phase10-startup.log",
                    "-o", "-c listen_addresses='' -c unix_socket_directories=/tmp -c port=55432 -c hba_file=/tmp/phase10-pg_hba.conf",
                    "-w", "start",
                ], timeout=300)
            except Exception as exc:
                try:
                    startup_log = self.runner.run([
                        "docker", "exec", container_name, "sh", "-lc",
                        "cat /tmp/phase10-startup.log 2>/dev/null || true",
                    ], timeout=30)
                except Exception as log_exc:
                    startup_log = f"could not read PostgreSQL startup log: {log_exc}"
                raise RuntimeError(
                    "isolated PostgreSQL restore failed to start; "
                    f"startup log follows:\n{startup_log or '(empty)'}"
                ) from exc
            raw = self.runner.run([
                "docker", "exec", "--user", "postgres", container_name,
                "psql", "-h", "/tmp", "-p", "55432", "-U", self.user, "-d", self.database,
                "-Atqc", "SELECT current_database() || '|' || pg_is_in_recovery()::text || '|' || (SELECT system_identifier::text FROM pg_control_system())",
            ], timeout=60)
            fields = raw.split("|")
            if len(fields) != 3 or fields[0] != self.database or fields[1] != "false":
                raise RuntimeError(f"restored instance did not reach an isolated writable recovery state: {raw!r}")
            return {
                "status": "PASS", "backup_path": str(backup), "isolated_container": container_name,
                "network": "none", "database": fields[0], "is_in_recovery": fields[1] == "true",
                "system_identifier": fields[2], "verified_with_pg_verifybackup": True,
                "note": "Restore smoke only. Container is isolated and removed before command completion; this is not time-targeted PITR.",
            }
        finally:
            if created:
                try:
                    self.runner.run(["docker", "rm", "-f", container_name], timeout=60)
                except Exception:
                    pass
    def restore_validate(self, backup_directory: Path) -> dict[str, Any]:
        """Restore an existing base backup in isolation and validate business data read-only."""
        from .restore_validation import (
            EXPECTED_TABLES, LEDGER_VALIDATION_SQL, build_restore_data_report,
        )

        backup = Path(backup_directory).expanduser().resolve()
        if not backup.is_dir() or not (backup / "backup_manifest").is_file():
            raise ValueError("backup directory must contain a PostgreSQL backup_manifest")
        metadata_path = backup.parent / "backup-report.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
        expected_system_identifier = metadata.get("system_identifier")

        self._ensure_tools_image()
        container_name = "dr-phase10-data-validate-" + uuid.uuid4().hex[:12]
        create_argv = [
            "docker", "create", "--name", container_name, "--network", "none",
            "--entrypoint", "sh", POSTGRES_TOOLS_IMAGE, "-c", "while :; do sleep 3600; done",
        ]
        created = False
        try:
            self.runner.run(create_argv, timeout=60)
            created = True
            self.runner.run(["docker", "start", container_name], timeout=30)
            self.runner.run(["docker", "exec", container_name, "mkdir", "-p", "/tmp/phase10-data"], timeout=30)
            self.runner.run(["docker", "cp", str(backup) + "/.", f"{container_name}:/tmp/phase10-data/"], timeout=600)
            self.runner.run([
                "docker", "exec", "--user", "0", container_name, "sh", "-lc",
                "chown -R postgres:postgres /tmp/phase10-data && chmod 700 /tmp/phase10-data "
                "&& printf 'local all all trust\\n' > /tmp/phase10-pg_hba.conf "
                "&& chown postgres:postgres /tmp/phase10-pg_hba.conf && chmod 644 /tmp/phase10-pg_hba.conf",
            ], timeout=120)
            self.runner.run([
                "docker", "exec", "--user", "postgres", container_name,
                "pg_verifybackup", "/tmp/phase10-data",
            ], timeout=600)
            try:
                self.runner.run([
                    "docker", "exec", "--user", "postgres", container_name,
                    "pg_ctl", "-D", "/tmp/phase10-data", "-l", "/tmp/phase10-startup.log",
                    "-o", "-c listen_addresses='' -c unix_socket_directories=/tmp -c port=55432 -c hba_file=/tmp/phase10-pg_hba.conf",
                    "-w", "start",
                ], timeout=300)
            except Exception as exc:
                try:
                    startup_log = self.runner.run([
                        "docker", "exec", container_name, "sh", "-lc",
                        "cat /tmp/phase10-startup.log 2>/dev/null || true",
                    ], timeout=30)
                except Exception as log_exc:
                    startup_log = f"could not read PostgreSQL startup log: {log_exc}"
                raise RuntimeError(
                    "isolated restore failed before data validation; startup log follows:\n"
                    f"{startup_log or '(empty)'}"
                ) from exc

            identity_raw = self.runner.run([
                "docker", "exec", "--user", "postgres", container_name,
                "psql", "-h", "/tmp", "-p", "55432", "-U", self.user, "-d", self.database,
                "-Atqc", "SELECT current_database() || '|' || pg_is_in_recovery()::text || '|' || (SELECT system_identifier::text FROM pg_control_system())",
            ], timeout=60)
            identity = identity_raw.split("|")
            if len(identity) != 3:
                raise RuntimeError(f"unexpected restored PostgreSQL identity response: {identity_raw!r}")

            tables_raw = self.runner.run([
                "docker", "exec", "--user", "postgres", container_name,
                "psql", "-h", "/tmp", "-p", "55432", "-U", self.user, "-d", self.database,
                "-At", "-c",
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='dr_kafka' AND table_name IN "
                "('processed_events','payment_effects','consumer_delivery_attempts') ORDER BY table_name",
            ], timeout=60)
            discovered_tables = [line.strip() for line in tables_raw.splitlines() if line.strip()]
            ledger_raw = None
            if set(EXPECTED_TABLES).issubset(discovered_tables):
                ledger_raw = self.runner.run([
                    "docker", "exec", "--user", "postgres", container_name,
                    "psql", "-h", "/tmp", "-p", "55432", "-U", self.user, "-d", self.database,
                    "-At", "-F", "|", "-c", LEDGER_VALIDATION_SQL,
                ], timeout=120)

            report = build_restore_data_report(
                database=identity[0], is_in_recovery=(identity[1] == "true"),
                system_identifier=identity[2], expected_system_identifier=(str(expected_system_identifier) if expected_system_identifier else None),
                discovered_tables=discovered_tables, ledger_raw=ledger_raw,
            )
            report.update({
                "backup_path": str(backup), "isolated_container": container_name,
                "network": "none", "verified_with_pg_verifybackup": True,
                "note": "Data validation is read-only; container is removed before command completion.",
            })
            return report
        finally:
            if created:
                try:
                    self.runner.run(["docker", "rm", "-f", container_name], timeout=60)
                except Exception:
                    pass

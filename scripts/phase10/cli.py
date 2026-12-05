"""CLI for Phase 10 live data evidence, backup validation and recovery reports."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .exercise import run_data_recovery_exercise
from .kafka import DEFAULT_GROUP, DEFAULT_TOPIC, KafkaLabAdapter
from .ledger import BusinessLedgerReconciler
from .postgres import PostgresLabAdapter
from .pitr import PitrProfileAdapter
from .recovery import build_recovery_point_report


def _print(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True, default=str))


def _live_report(root: Path) -> dict[str, Any]:
    pg = PostgresLabAdapter(root=root)
    pair = pg.inspect_pair()
    kafka_replication = None
    consumer_offsets = None
    ledger = None
    kafka_adapter = KafkaLabAdapter(root=root)
    if pair.primary_region:
        source, target = pair.primary_region, "B" if pair.primary_region == "A" else "A"
        try:
            direction = kafka_adapter.mm2_direction()
            expected_direction = f"{source}_TO_{target}"
            running = kafka_adapter.running_services()
            broker_ready = {region: kafka_adapter.broker_ready(region) for region in ("A", "B")}
            comparison = kafka_adapter.compare_replication(source, target)
            kafka_replication = comparison.to_dict()
            kafka_replication["mm2_direction"] = direction
            kafka_replication["expected_mm2_direction"] = expected_direction
            kafka_replication["runtime"] = {
                "running_services": list(running),
                "broker_ready": broker_ready,
                "mm2_running": "mm2" in running,
            }
            if direction != expected_direction:
                kafka_replication["status"] = "BLOCKED"
                kafka_replication["blockers"].append(
                    f"MM2 config direction {direction!r} does not match PostgreSQL writer direction {expected_direction}"
                )
            if not broker_ready.get("A") or not broker_ready.get("B"):
                kafka_replication["status"] = "BLOCKED"
                kafka_replication["blockers"].append("one or both Kafka brokers are not ready")
            if "mm2" not in running:
                kafka_replication["status"] = "BLOCKED"
                kafka_replication["blockers"].append("MirrorMaker 2 service is not running")
        except Exception as exc:
            kafka_replication = {"status": "UNKNOWN", "blockers": [f"Kafka replication probe failed: {exc}"]}
        try:
            consumer_offsets = kafka_adapter.validate_translated_consumer_offsets(
                source, target, group=DEFAULT_GROUP, topic=DEFAULT_TOPIC,
            )
        except Exception as exc:
            consumer_offsets = {"status": "UNKNOWN", "blockers": [f"consumer offset probe failed: {exc}"]}
    try:
        ledger = BusinessLedgerReconciler(pg).reconcile().to_dict()
    except Exception as exc:
        ledger = {"status": "UNKNOWN", "blockers": [f"ledger reconciliation failed: {exc}"]}
    report = build_recovery_point_report(
        pair.to_dict(), kafka_replication, consumer_offsets, ledger,
    )
    pitr = pg.pitr_preflight()
    report["recovery_capabilities"] = {
        "online_base_backup": "AVAILABLE_ON_DEMAND" if pair.status == "PASS" else "BLOCKED",
        "base_backup_restore_smoke": "AVAILABLE_ON_DEMAND" if pair.status == "PASS" else "BLOCKED",
        "time_targeted_pitr": pitr,
    }
    report["recovery_capabilities"]["time_targeted_pitr"]["acceptance"] = (
        "PREFLIGHT_ONLY" if pitr.get("pitr_ready") else "BLOCKED"
    )
    if report["status"] == "PASS" and not pitr.get("pitr_ready"):
        report["decision"] = "DATA_CONSISTENCY_PASS_PITR_BLOCKED"
    elif report["status"] == "PASS":
        report["decision"] = "DATA_CONSISTENCY_PASS_PITR_PREFLIGHT_ONLY"
    report["phase9_authority"] = _read_optional_authority(root)
    if report["phase9_authority"] and report["phase9_authority"].get("holder_region"):
        authority_region = report["phase9_authority"]["holder_region"]
        report["authority_matches_postgres_writer"] = authority_region == pair.primary_region
        if authority_region != pair.primary_region:
            report["status"] = "FAIL"
            report["decision"] = "NO_GO"
            report["blockers"].append("Phase 9 authority lease holder does not match observed PostgreSQL primary")
    else:
        report["authority_matches_postgres_writer"] = None
        report["notes"] = ["No persisted Phase 9 lease found in .dr-phase9/authority.db; authority cross-check is not applicable to this run."]
    return report


def _read_optional_authority(root: Path) -> dict[str, Any] | None:
    database = root / ".dr-phase9/authority.db"
    if not database.is_file():
        return None
    try:
        from scripts.phase9.store import AuthorityStore
        lease = AuthorityStore(database).current_lease()
        return lease.to_dict() if lease else None
    except Exception as exc:
        return {"error": str(exc)}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="DR Production 2.0 Phase 10 data consistency and recovery")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help="repository root")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("inspect-postgres", help="read-only PostgreSQL A/B role, timeline and WAL evidence")
    kafka = sub.add_parser("inspect-kafka", help="read-only Kafka broker/topic/group offset evidence")
    kafka.add_argument("--region", choices=["A", "B", "both"], default="both")
    kafka.add_argument("--topic", default=DEFAULT_TOPIC)
    kafka.add_argument("--group", default=DEFAULT_GROUP)

    sub.add_parser("ledger-reconcile", help="read-only dr_kafka A/B ledger digest reconciliation")
    sub.add_parser("pitr-preflight", help="check whether existing PostgreSQL WAL archive settings permit PITR design")

    pitr_create = sub.add_parser(
        "pitr-profile-create",
        help="create a separate network-isolated PITR profile from an existing verified base backup",
    )
    pitr_create.add_argument("--backup-dir", type=Path, required=True)
    sub.add_parser("pitr-profile-status", help="inspect the dedicated PITR source clone and WAL archive")
    sub.add_parser("pitr-profile-start", help="start the existing dedicated PITR profile without recreating its volumes")
    sub.add_parser("pitr-profile-stop", help="stop only the dedicated PITR source container; preserve its volumes")
    sub.add_parser("pitr-acceptance", help="run a new base backup, archive WAL and prove time-targeted PITR")

    backup = sub.add_parser("backup", help="create and verify an online base backup from the unique primary")
    backup.add_argument("--output-root", type=Path, default=None)

    restore = sub.add_parser("restore-smoke", help="restore a base backup in an isolated no-network disposable container")
    restore.add_argument("--backup-dir", type=Path, required=True)

    validate_restore = sub.add_parser("restore-validate", help="restore a backup in isolation and validate restored business data read-only")
    validate_restore.add_argument("--backup-dir", type=Path, required=True)

    report = sub.add_parser("report", help="collect live evidence and build a cross-layer recovery-point report")
    report.add_argument("--output", type=Path, default=None)

    sub.add_parser("exercise", help="run deterministic Phase 10 data consistency scenarios")
    args = parser.parse_args(argv)
    root = args.root.expanduser().resolve()

    try:
        if args.command == "inspect-postgres":
            result = PostgresLabAdapter(root=root).inspect_pair().to_dict()
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        elif args.command == "inspect-kafka":
            adapter = KafkaLabAdapter(root=root)
            regions = ["A", "B"] if args.region == "both" else [args.region]
            result = {region: adapter.inspect_region(region, args.topic, args.group) for region in regions}
            result["mm2_direction"] = adapter.mm2_direction()
            _print(result)
            if any(not item.get("broker_ready") or item.get("error") for item in result.values() if isinstance(item, dict)):
                raise SystemExit(2)
        elif args.command == "ledger-reconcile":
            result = BusinessLedgerReconciler(PostgresLabAdapter(root=root)).reconcile().to_dict()
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        elif args.command == "pitr-preflight":
            result = PostgresLabAdapter(root=root).pitr_preflight()
            _print(result)
            if not result["pitr_ready"]:
                raise SystemExit(2)
        elif args.command == "pitr-profile-create":
            result = PitrProfileAdapter(root=root).profile_create(args.backup_dir)
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        elif args.command == "pitr-profile-status":
            result = PitrProfileAdapter(root=root).profile_status()
            _print(result)
        elif args.command == "pitr-profile-start":
            result = PitrProfileAdapter(root=root).profile_start()
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        elif args.command == "pitr-profile-stop":
            result = PitrProfileAdapter(root=root).profile_stop()
            _print(result)
        elif args.command == "pitr-acceptance":
            result = PitrProfileAdapter(root=root).run_acceptance()
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        elif args.command == "backup":
            result = PostgresLabAdapter(root=root).create_base_backup(output_root=args.output_root)
            _print(result)
        elif args.command == "restore-smoke":
            result = PostgresLabAdapter(root=root).restore_smoke(args.backup_dir)
            _print(result)
        elif args.command == "restore-validate":
            result = PostgresLabAdapter(root=root).restore_validate(args.backup_dir)
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        elif args.command == "report":
            result = _live_report(root)
            if args.output:
                output = args.output.expanduser()
                if not output.is_absolute():
                    output = root / output
                if output.exists():
                    raise FileExistsError(f"refusing to overwrite existing report: {output}")
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                result["report_path"] = str(output.resolve())
            _print(result)
            if result["status"] != "PASS":
                raise SystemExit(2)
        else:
            result = run_data_recovery_exercise()
            _print(result)
            if not result["passed"]:
                raise SystemExit(1)
    except SystemExit:
        raise
    except Exception as exc:
        _print({"status": "ERROR", "error": str(exc), "command": args.command})
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()

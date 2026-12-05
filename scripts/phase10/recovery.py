"""Cross-layer recovery-point report composition; evidence only, no cutover actions."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def build_recovery_point_report(
    postgres: dict[str, Any],
    kafka_replication: dict[str, Any] | None,
    consumer_offsets: dict[str, Any] | None,
    ledger: dict[str, Any] | None,
    *,
    expected_authority_region: str | None = None,
) -> dict[str, Any]:
    blockers: list[str] = []
    checks: dict[str, str] = {}
    pg_status = str(postgres.get("status", "UNKNOWN"))
    checks["postgres_replication"] = "FAIL" if pg_status == "BLOCKED" else pg_status
    blockers.extend(postgres.get("blockers", []))
    primary = postgres.get("primary_region")
    if expected_authority_region and primary != expected_authority_region:
        checks["authority_matches_postgres_writer"] = "FAIL"
        blockers.append("Phase 9 authority region does not match the observed PostgreSQL primary")
    elif expected_authority_region:
        checks["authority_matches_postgres_writer"] = "PASS"
    if kafka_replication is None:
        checks["kafka_replication"] = "UNKNOWN"
        blockers.append("Kafka replication evidence was not collected")
    else:
        value = str(kafka_replication.get("status", "UNKNOWN"))
        checks["kafka_replication"] = "FAIL" if value == "BLOCKED" else value
        blockers.extend(kafka_replication.get("blockers", []))
    if consumer_offsets is None:
        checks["consumer_offset_translation"] = "UNKNOWN"
        blockers.append("translated consumer offset evidence was not collected")
    else:
        value = str(consumer_offsets.get("status", "UNKNOWN"))
        checks["consumer_offset_translation"] = "FAIL" if value == "BLOCKED" else value
        blockers.extend(consumer_offsets.get("blockers", []))
    if ledger is None:
        checks["business_ledger"] = "UNKNOWN"
        blockers.append("business ledger evidence was not collected")
    else:
        value = str(ledger.get("status", "UNKNOWN"))
        checks["business_ledger"] = "FAIL" if value == "BLOCKED" else value
        blockers.extend(ledger.get("blockers", []))
    statuses = set(checks.values())
    status = "PASS" if not blockers and statuses == {"PASS"} else (
        "FAIL" if "FAIL" in statuses else "UNKNOWN"
    )
    standby_region = postgres.get("standby_region")
    standby_evidence = postgres.get("regions", {}).get(standby_region, {}) if standby_region else {}
    return {
        "report_type": "dr-production-2.0-recovery-point",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "writer_region": primary,
        "standby_region": standby_region,
        "checks": checks,
        "rpo_evidence": {
            "postgres_wal_lag_bytes": postgres.get("wal_lag_bytes"),
            "standby_last_replay_at": standby_evidence.get("last_replay_at"),
            "kafka_replication_lag_records": (
                kafka_replication.get("lag_by_partition") if kafka_replication else None
            ),
            "rpo_seconds": None,
            "rpo_seconds_reason": "Not inferred from byte/record lag; requires timestamped business-event watermarks.",
        },
        "ledger": ledger,
        "kafka_replication": kafka_replication,
        "consumer_offsets": consumer_offsets,
        "blockers": blockers,
        "decision": "DATA_CONSISTENCY_EVIDENCE_PASS" if status == "PASS" else "NO_GO",
        "safety": "This report is observational; it never promotes PostgreSQL, switches MM2, replays events or changes Router traffic.",
    }

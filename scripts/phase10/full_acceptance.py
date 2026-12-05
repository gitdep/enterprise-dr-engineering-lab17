"""Pure helpers for the Phase 10 Local Lab final acceptance package."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import json


REQUIRED_PITR_FIELDS = (
    "pre_target_data_present",
    "post_target_data_absent",
    "system_identifier_matches",
    "wal_archive_read_only_in_restore",
    "source_profile_volumes_preserved",
)


def evaluate_pitr_acceptance(report: dict[str, Any]) -> dict[str, Any]:
    """Fail closed unless the saved PITR report contains the required runtime evidence."""
    blockers: list[str] = []
    if report.get("status") != "PASS":
        blockers.append("saved time-targeted PITR report status is not PASS")
    for field in REQUIRED_PITR_FIELDS:
        if report.get(field) is not True:
            blockers.append(f"PITR acceptance field {field} is not true")
    if report.get("network") != "none":
        blockers.append("PITR restore was not performed with network=none")
    if report.get("phase7_runtime_mutated") is not False:
        blockers.append("PITR report does not prove Phase 7.3 runtime remained unchanged")
    if report.get("is_in_recovery") is not False:
        blockers.append("PITR restore did not report is_in_recovery=false")
    if report.get("source_system_identifier") != report.get("restored_system_identifier"):
        blockers.append("PITR source and restored system identifiers do not match")
    if report.get("blockers"):
        blockers.extend(str(item) for item in report["blockers"])

    expected = set(report.get("expected_markers", []))
    observed = set(report.get("observed_markers", []))
    required_markers = {"BASELINE", "BEFORE_TARGET"}
    if not required_markers.issubset(expected):
        blockers.append("PITR expected marker set is missing BASELINE or BEFORE_TARGET")
    if not required_markers.issubset(observed):
        blockers.append("PITR restore is missing BASELINE or BEFORE_TARGET data")
    if "AFTER_TARGET" in observed or report.get("post_target_data_absent") is not True:
        blockers.append("PITR restore contains or does not exclude AFTER_TARGET data")

    return {
        "status": "PASS" if not blockers else "FAIL",
        "run_id": report.get("run_id"),
        "report_path": report.get("report_path"),
        "recovery_target_time_utc": report.get("recovery_target_time_utc"),
        "archive_stats": report.get("archive_stats"),
        "archived_wal_segment": report.get("archived_wal_segment"),
        "expected_markers": sorted(expected),
        "observed_markers": sorted(observed),
        "system_identifier": report.get("restored_system_identifier"),
        "blockers": blockers,
    }


def load_latest_pitr_acceptance(root: Path) -> tuple[Path | None, dict[str, Any] | None]:
    """Load the newest persisted PITR report; newest failed evidence is not hidden by older PASS."""
    runs = Path(root) / ".dr-phase10" / "pitr" / "runs"
    candidates = sorted(runs.glob("*/pitr-acceptance.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for candidate in candidates:
        try:
            return candidate.resolve(), json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return candidate.resolve(), None
    return None, None


def build_full_phase10_acceptance(
    live_report: dict[str, Any],
    restore_validation: dict[str, Any],
    pitr_evidence: dict[str, Any],
    exercise_result: dict[str, Any],
    *,
    pitr_report_path: str | None,
) -> dict[str, Any]:
    """Combine current live data-plane evidence with persisted restore/PITR acceptance."""
    checks = {
        "10.1_postgres_a_b_replication": live_report.get("checks", {}).get("postgres_replication", "UNKNOWN"),
        "10.3_kafka_a_b_topic_replication": live_report.get("checks", {}).get("kafka_replication", "UNKNOWN"),
        "10.4_mm2_translated_payment_offsets": live_report.get("checks", {}).get("consumer_offset_translation", "UNKNOWN"),
        "10.5_business_ledger_a_b": live_report.get("checks", {}).get("business_ledger", "UNKNOWN"),
        "10.6_cross_layer_recovery_point_report": live_report.get("status", "UNKNOWN"),
        "10.7_deterministic_replay_guard_exercise": "PASS" if exercise_result.get("passed") is True else "FAIL",
        "10.2a_data_level_restore": restore_validation.get("status", "UNKNOWN"),
        "10.2b_time_targeted_pitr": pitr_evidence.get("status", "UNKNOWN"),
    }
    blockers: list[str] = []
    for name, status in checks.items():
        if status != "PASS":
            blockers.append(f"{name} is {status}")
    blockers.extend(live_report.get("blockers", []))
    blockers.extend(restore_validation.get("blockers", []))
    blockers.extend(pitr_evidence.get("blockers", []))

    live_pitr_preflight = live_report.get("recovery_capabilities", {}).get("time_targeted_pitr", {})
    limitations = [
        "Phase 7.3 PostgreSQL A/B live services retain archive_mode=off; PITR acceptance was demonstrated on the separate isolated recovery profile.",
        "Phase 10.7 replay guard and transactional outbox remain validated contracts; they are not yet wired into the Phase 7.3 payment producer/consumer loop.",
        "Kafka retained-log length and consumer-lag parity are progress/offset evidence, not record-by-record payload checksums or exactly-once proof.",
        "Local A/B services and PITR archive reside on one Mac/Docker host; independent-region and host-loss durability are not proven.",
        "Production RPO/RTO are not claimed; rpo_seconds remains null without timestamped business-event watermarks and timed recovery exercises.",
    ]
    if live_report.get("authority_matches_postgres_writer") is None:
        limitations.append("No persisted Phase 9 authority lease was available for a current authority-to-PostgreSQL-writer cross-check.")

    return {
        "report_type": "dr-production-2.0-full-phase10-acceptance",
        "acceptance_level": "LOCAL_LAB",
        "status": "PASS" if not blockers and all(value == "PASS" for value in checks.values()) else "NO_GO",
        "decision": "LOCAL_LAB_PHASE10_ACCEPTED_WITH_SCOPE_LIMITATIONS" if not blockers and all(value == "PASS" for value in checks.values()) else "NO_GO",
        "checks": checks,
        "evidence": {
            "recovery_point_report": live_report,
            "data_level_restore_validation": restore_validation,
            "time_targeted_pitr": pitr_evidence,
            "time_targeted_pitr_report_path": pitr_report_path,
            "deterministic_data_recovery_exercise": exercise_result,
            "live_phase7_pitr_preflight": {
                "pitr_ready": live_pitr_preflight.get("pitr_ready"),
                "archive_mode": live_pitr_preflight.get("archive_mode"),
                "archive_command": live_pitr_preflight.get("archive_command"),
                "interpretation": "This is the existing Phase 7.3 A/B preflight, not the dedicated recovery-profile PITR acceptance.",
            },
        },
        "rpo_seconds": None,
        "phase10_7_runtime_integration": "CONTRACT_ONLY_NOT_WIRED_TO_PHASE7_PRODUCER_CONSUMER",
        "automated_unit_tests": "MUST_BE_RUN_SEPARATELY_WITH_python3.12_-m_unittest_discover",
        "scope_limitations": limitations,
        "blockers": blockers,
        "safety": "Read-only live evidence plus isolated disposable restore; no MM2 direction change, Kafka offset reset, PostgreSQL promotion, Router cutover or Phase 7.3 runtime mutation.",
    }

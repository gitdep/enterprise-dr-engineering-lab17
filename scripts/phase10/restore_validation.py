"""Pure data-level acceptance checks for an isolated PostgreSQL restore."""
from __future__ import annotations

from typing import Any

EXPECTED_TABLES = (
    "processed_events",
    "payment_effects",
    "consumer_delivery_attempts",
)

LEDGER_VALIDATION_SQL = r"""
SELECT
  (SELECT count(*)::text FROM dr_kafka.processed_events),
  (SELECT count(DISTINCT idempotency_key)::text FROM dr_kafka.processed_events),
  (SELECT count(*) FILTER (WHERE idempotency_key IS NULL)::text FROM dr_kafka.processed_events),
  (SELECT md5(COALESCE(string_agg(row_to_json(t)::text, E'\n' ORDER BY row_to_json(t)::text), '')) FROM dr_kafka.processed_events t),
  (SELECT count(*)::text FROM dr_kafka.payment_effects),
  (SELECT count(DISTINCT idempotency_key)::text FROM dr_kafka.payment_effects),
  (SELECT count(*) FILTER (WHERE idempotency_key IS NULL)::text FROM dr_kafka.payment_effects),
  (SELECT md5(COALESCE(string_agg(row_to_json(t)::text, E'\n' ORDER BY row_to_json(t)::text), '')) FROM dr_kafka.payment_effects t),
  (SELECT count(*)::text FROM dr_kafka.processed_events p WHERE NOT EXISTS
      (SELECT 1 FROM dr_kafka.payment_effects e WHERE e.idempotency_key=p.idempotency_key)),
  (SELECT count(*)::text FROM dr_kafka.payment_effects e WHERE NOT EXISTS
      (SELECT 1 FROM dr_kafka.processed_events p WHERE p.idempotency_key=e.idempotency_key)),
  (SELECT count(*)::text FROM dr_kafka.consumer_delivery_attempts),
  (SELECT md5(COALESCE(string_agg(row_to_json(t)::text, E'\n' ORDER BY row_to_json(t)::text), '')) FROM dr_kafka.consumer_delivery_attempts t)
""".strip()


def build_restore_data_report(
    *,
    database: str,
    is_in_recovery: bool,
    system_identifier: str,
    expected_system_identifier: str | None,
    discovered_tables: list[str],
    ledger_raw: str | None,
) -> dict[str, Any]:
    blockers: list[str] = []
    missing = sorted(set(EXPECTED_TABLES) - set(discovered_tables))
    if missing:
        blockers.append("missing required tables: " + ", ".join(missing))
    if is_in_recovery:
        blockers.append("restored PostgreSQL is still in recovery/read-only standby state")
    if expected_system_identifier and system_identifier != expected_system_identifier:
        blockers.append("restored system identifier does not match backup metadata")

    ledger: dict[str, Any] | None = None
    if not missing:
        try:
            fields = (ledger_raw or "").strip().split("|")
            if len(fields) != 12:
                raise ValueError(f"expected 12 ledger fields, received {len(fields)}")
            nums = [int(fields[index]) for index in (0, 1, 2, 4, 5, 6, 8, 9, 10)]
            (processed_rows, processed_distinct, processed_nulls,
             payment_rows, payment_distinct, payment_nulls,
             processed_without_effect, effect_without_processed,
             delivery_attempt_rows) = nums
            ledger = {
                "processed_events": {
                    "rows": processed_rows,
                    "distinct_idempotency_keys": processed_distinct,
                    "null_idempotency_keys": processed_nulls,
                    "duplicate_idempotency_keys": processed_rows - processed_distinct - processed_nulls,
                    "row_digest": fields[3],
                },
                "payment_effects": {
                    "rows": payment_rows,
                    "distinct_idempotency_keys": payment_distinct,
                    "null_idempotency_keys": payment_nulls,
                    "duplicate_idempotency_keys": payment_rows - payment_distinct - payment_nulls,
                    "row_digest": fields[7],
                },
                "consumer_delivery_attempts": {
                    "rows": delivery_attempt_rows,
                    "row_digest": fields[11],
                },
                "processed_without_payment_effect": processed_without_effect,
                "payment_effect_without_processed_event": effect_without_processed,
            }
            for table in ("processed_events", "payment_effects"):
                item = ledger[table]
                if item["null_idempotency_keys"]:
                    blockers.append(f"{table} contains NULL idempotency_key values")
                if item["duplicate_idempotency_keys"]:
                    blockers.append(f"{table} contains duplicate idempotency keys")
            if processed_without_effect:
                blockers.append("processed_events contains rows without payment_effects")
            if effect_without_processed:
                blockers.append("payment_effects contains rows without processed_events")
            if processed_rows != payment_rows:
                blockers.append("processed_events and payment_effects row counts differ")
        except Exception as exc:
            blockers.append(f"could not parse restored ledger evidence: {exc}")

    return {
        "status": "PASS" if not blockers else "FAIL",
        "database": database,
        "is_in_recovery": is_in_recovery,
        "system_identifier": system_identifier,
        "expected_system_identifier": expected_system_identifier,
        "system_identifier_matches_backup": (
            system_identifier == expected_system_identifier if expected_system_identifier else None
        ),
        "required_tables": list(EXPECTED_TABLES),
        "discovered_tables": sorted(discovered_tables),
        "ledger": ledger,
        "blockers": blockers,
        "source_baseline_comparison": "NOT_PERFORMED",
        "source_baseline_note": (
            "This existing backup has no ledger snapshot captured in its backup metadata; "
            "current live source rows are not a safe substitute for backup-time evidence."
        ),
        "scope": "read-only structural and business-invariant checks inside an isolated restored instance",
    }

"""Read-only business-ledger consistency checks for the Phase 7.3 sink schema."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .postgres import PostgresLabAdapter


@dataclass(frozen=True)
class LedgerRegionEvidence:
    region: str
    status: str
    processed_rows: int | None = None
    processed_distinct_keys: int | None = None
    processed_digest: str | None = None
    payment_effect_rows: int | None = None
    payment_effect_distinct_keys: int | None = None
    payment_effect_digest: str | None = None
    processed_without_effect: int | None = None
    effect_without_processed: int | None = None
    delivery_attempt_rows: int | None = None
    delivery_attempt_digest: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LedgerPairReport:
    status: str
    region_a: LedgerRegionEvidence
    region_b: LedgerRegionEvidence
    cross_region_digest_match: bool | None
    blockers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "regions": {"A": self.region_a.to_dict(), "B": self.region_b.to_dict()},
            "cross_region_digest_match": self.cross_region_digest_match,
            "blockers": list(self.blockers),
            "scope": "full-table row digest for the local lab ledger; not a scalable production Merkle reconciliation",
        }


class BusinessLedgerReconciler:
    def __init__(self, postgres: PostgresLabAdapter):
        self.postgres = postgres

    def inspect_region(self, region: str) -> LedgerRegionEvidence:
        region = region.upper()
        sql = r"""
SELECT
  (SELECT count(*)::text FROM dr_kafka.processed_events),
  (SELECT count(DISTINCT idempotency_key)::text FROM dr_kafka.processed_events),
  (SELECT md5(COALESCE(string_agg(row_to_json(t)::text, E'\n' ORDER BY idempotency_key), '')) FROM dr_kafka.processed_events t),
  (SELECT count(*)::text FROM dr_kafka.payment_effects),
  (SELECT count(DISTINCT idempotency_key)::text FROM dr_kafka.payment_effects),
  (SELECT md5(COALESCE(string_agg(row_to_json(t)::text, E'\n' ORDER BY idempotency_key), '')) FROM dr_kafka.payment_effects t),
  (SELECT count(*)::text FROM dr_kafka.processed_events p WHERE NOT EXISTS
      (SELECT 1 FROM dr_kafka.payment_effects e WHERE e.idempotency_key=p.idempotency_key)),
  (SELECT count(*)::text FROM dr_kafka.payment_effects e WHERE NOT EXISTS
      (SELECT 1 FROM dr_kafka.processed_events p WHERE p.idempotency_key=e.idempotency_key)),
  (SELECT count(*)::text FROM dr_kafka.consumer_delivery_attempts),
  (SELECT md5(COALESCE(string_agg(row_to_json(t)::text, E'\n' ORDER BY row_to_json(t)::text), '')) FROM dr_kafka.consumer_delivery_attempts t)
""".strip()
        try:
            fields = self.postgres.query(region, sql, timeout=90).split("|")
            if len(fields) != 10:
                raise RuntimeError(f"expected 10 ledger evidence fields, received {len(fields)}")
            values = [int(fields[i]) for i in (0, 1, 3, 4, 6, 7, 8)]
            return LedgerRegionEvidence(
                region=region, status="PASS", processed_rows=values[0], processed_distinct_keys=values[1],
                processed_digest=fields[2], payment_effect_rows=values[2],
                payment_effect_distinct_keys=values[3], payment_effect_digest=fields[5],
                processed_without_effect=values[4], effect_without_processed=values[5],
                delivery_attempt_rows=values[6], delivery_attempt_digest=fields[9],
            )
        except Exception as exc:
            return LedgerRegionEvidence(region=region, status="UNKNOWN", error=str(exc))

    def reconcile(self) -> LedgerPairReport:
        a, b = self.inspect_region("A"), self.inspect_region("B")
        blockers: list[str] = []
        for evidence in (a, b):
            if evidence.status != "PASS":
                blockers.append(f"Region {evidence.region} ledger evidence unavailable: {evidence.error}")
                continue
            if evidence.processed_rows != evidence.processed_distinct_keys:
                blockers.append(f"Region {evidence.region} processed_events contains duplicate idempotency keys")
            if evidence.payment_effect_rows != evidence.payment_effect_distinct_keys:
                blockers.append(f"Region {evidence.region} payment_effects contains duplicate idempotency keys")
            if evidence.processed_without_effect:
                blockers.append(f"Region {evidence.region} has processed events without payment effects")
            if evidence.effect_without_processed:
                blockers.append(f"Region {evidence.region} has payment effects without processed events")
            if evidence.processed_rows != evidence.payment_effect_rows:
                blockers.append(f"Region {evidence.region} processed-event and payment-effect counts differ")
        digest_match: bool | None = None
        if a.status == "PASS" and b.status == "PASS":
            digest_match = (
                a.processed_digest == b.processed_digest
                and a.payment_effect_digest == b.payment_effect_digest
                and a.delivery_attempt_digest == b.delivery_attempt_digest
            )
            if not digest_match:
                blockers.append("Region A/B business ledger row digests differ")
        return LedgerPairReport(
            status="PASS" if not blockers else ("UNKNOWN" if a.status != "PASS" or b.status != "PASS" else "FAIL"),
            region_a=a, region_b=b, cross_region_digest_match=digest_match,
            blockers=tuple(blockers),
        )

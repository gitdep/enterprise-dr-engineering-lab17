"""Validated event contract and deterministic payload hashing."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID


class EventContractError(ValueError):
    """Raised when an event violates the payment event contract."""


def canonical_json(value: dict[str, Any]) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def payload_sha256(value: dict[str, Any]) -> str:
    """Fingerprint the business request, excluding transport-generated metadata.

    Reusing one idempotency key with a new event UUID/timestamp but the same
    business fields is a duplicate. Reusing it with a different account,
    amount, currency or event type is a conflict.
    """
    business_fields = (
        "schema_version",
        "event_type",
        "idempotency_key",
        "account_id",
        "amount_minor",
        "currency",
    )
    business_payload = {field: value[field] for field in business_fields}
    return hashlib.sha256(canonical_json(business_payload)).hexdigest()


def make_payment_event(
    *,
    event_id: str,
    idempotency_key: str,
    account_id: str,
    amount_minor: int,
    currency: str = "VND",
) -> dict[str, Any]:
    event = {
        "schema_version": 1,
        "event_id": event_id,
        "event_type": "payment.transfer.created",
        "idempotency_key": idempotency_key,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "account_id": account_id,
        "amount_minor": amount_minor,
        "currency": currency,
    }
    validate_payment_event(event)
    return event


def validate_payment_event(event: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise EventContractError("event must be a JSON object")
    required = {
        "schema_version",
        "event_id",
        "event_type",
        "idempotency_key",
        "occurred_at",
        "account_id",
        "amount_minor",
        "currency",
    }
    missing = sorted(required - event.keys())
    if missing:
        raise EventContractError(f"missing event fields: {', '.join(missing)}")
    if (
        not isinstance(event["schema_version"], int)
        or isinstance(event["schema_version"], bool)
        or event["schema_version"] != 1
    ):
        raise EventContractError("unsupported schema_version")
    if event["event_type"] != "payment.transfer.created":
        raise EventContractError("unsupported event_type")
    try:
        UUID(str(event["event_id"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise EventContractError("event_id must be a UUID") from exc
    for field in ("idempotency_key", "account_id", "currency"):
        if not isinstance(event[field], str) or not event[field].strip():
            raise EventContractError(f"{field} must be a non-empty string")
    if len(event["idempotency_key"]) > 256 or len(event["account_id"]) > 128:
        raise EventContractError("idempotency_key/account_id exceeds the contract length limit")
    if len(event["currency"]) != 3 or not event["currency"].isalpha() or not event["currency"].isupper():
        raise EventContractError("currency must be a 3-letter uppercase code")
    if not isinstance(event["amount_minor"], int) or isinstance(event["amount_minor"], bool):
        raise EventContractError("amount_minor must be an integer in minor currency units")
    if event["amount_minor"] <= 0 or event["amount_minor"] > 9223372036854775807:
        raise EventContractError("amount_minor must be a positive signed BIGINT value")
    try:
        occurred_at = datetime.fromisoformat(str(event["occurred_at"]).replace("Z", "+00:00"))
        if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
            raise EventContractError("occurred_at must include a UTC offset")
    except ValueError as exc:
        raise EventContractError("occurred_at must be an ISO-8601 timestamp") from exc
    return event


def mark_probe_event(event: dict[str, Any], run_id: str, sequence: int) -> dict[str, Any]:
    """Attach run-scoped sequence metadata without changing business identity.

    Probe metadata is deliberately excluded from payload_sha256 so the same
    payment event retains its business fingerprint when mirrored by MM2.
    """
    import re

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,35}", run_id):
        raise EventContractError("run_id must be 1-36 safe characters")
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
        raise EventContractError("probe sequence must be a non-negative integer")
    marked = dict(event)
    marked["dr_probe_run_id"] = run_id
    marked["dr_probe_seq"] = sequence
    marked["dr_probe_sent_at"] = marked["occurred_at"]
    return marked

"""Deterministic duplicate/conflicting-event classification for replay safety."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum


class ReplayDisposition(str, Enum):
    APPLY = "APPLY"
    DUPLICATE = "DUPLICATE"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True)
class ReplayRecord:
    event_id: str
    idempotency_key: str
    payload_sha256: str


@dataclass(frozen=True)
class ReplayDecision:
    disposition: ReplayDisposition
    reason: str
    existing_event_id: str | None = None


class ReplayGuard:
    """In-memory reference model; SQL migration supplies the PostgreSQL contract."""
    def __init__(self):
        self._by_event: dict[str, ReplayRecord] = {}
        self._by_key: dict[str, ReplayRecord] = {}

    @staticmethod
    def payload_hash(payload: bytes | str) -> str:
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
        return hashlib.sha256(raw).hexdigest()

    def classify(self, event_id: str, idempotency_key: str, payload: bytes | str) -> ReplayDecision:
        if not event_id.strip() or not idempotency_key.strip():
            raise ValueError("event_id and idempotency_key are required")
        digest = self.payload_hash(payload)
        by_event = self._by_event.get(event_id)
        by_key = self._by_key.get(idempotency_key)
        existing = by_event or by_key
        if existing is None:
            record = ReplayRecord(event_id, idempotency_key, digest)
            self._by_event[event_id] = record
            self._by_key[idempotency_key] = record
            return ReplayDecision(ReplayDisposition.APPLY, "new event identity and payload")
        if (
            by_event is not None and by_key is not None
            and by_event == by_key
            and existing.event_id == event_id
            and existing.idempotency_key == idempotency_key
            and existing.payload_sha256 == digest
        ):
            return ReplayDecision(ReplayDisposition.DUPLICATE, "same event, idempotency key and payload", existing.event_id)
        return ReplayDecision(
            ReplayDisposition.CONFLICT,
            "event id or idempotency key was reused with a different identity or payload",
            existing.event_id,
        )

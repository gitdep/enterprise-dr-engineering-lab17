from __future__ import annotations

import unittest
from uuid import uuid4

from deploy.kafka.app.event_contract import (
    EventContractError,
    make_payment_event,
    payload_sha256,
    validate_payment_event,
)


class KafkaEventContractTests(unittest.TestCase):
    def _event(self):
        return make_payment_event(
            event_id=str(uuid4()),
            idempotency_key="intent-001",
            account_id="alice",
            amount_minor=12500,
        )

    def test_valid_payment_event_round_trips(self):
        event = self._event()
        self.assertIs(validate_payment_event(event), event)
        self.assertEqual(len(payload_sha256(event)), 64)

    def test_hash_is_independent_of_json_key_order(self):
        event = self._event()
        reverse = dict(reversed(list(event.items())))
        self.assertEqual(payload_sha256(event), payload_sha256(reverse))

    def test_business_fingerprint_ignores_transport_generated_metadata(self):
        event = self._event()
        retried = dict(event)
        retried["event_id"] = str(uuid4())
        retried["occurred_at"] = "2026-11-29T00:00:00+00:00"
        self.assertEqual(payload_sha256(event), payload_sha256(retried))

    def test_business_fingerprint_detects_idempotency_key_payload_conflict(self):
        event = self._event()
        changed = dict(event)
        changed["amount_minor"] += 1
        self.assertNotEqual(payload_sha256(event), payload_sha256(changed))

    def test_rejects_non_positive_amount(self):
        event = self._event()
        event["amount_minor"] = 0
        with self.assertRaises(EventContractError):
            validate_payment_event(event)

    def test_rejects_bool_as_integer_amount(self):
        event = self._event()
        event["amount_minor"] = True
        with self.assertRaises(EventContractError):
            validate_payment_event(event)

    def test_rejects_unknown_schema_version(self):
        event = self._event()
        event["schema_version"] = 2
        with self.assertRaises(EventContractError):
            validate_payment_event(event)

    def test_rejects_boolean_schema_version(self):
        event = self._event()
        event["schema_version"] = True
        with self.assertRaises(EventContractError):
            validate_payment_event(event)

    def test_rejects_timestamp_without_timezone(self):
        event = self._event()
        event["occurred_at"] = "2026-11-29T12:00:00"
        with self.assertRaises(EventContractError):
            validate_payment_event(event)

    def test_rejects_invalid_event_uuid(self):
        event = self._event()
        event["event_id"] = "not-a-uuid"
        with self.assertRaises(EventContractError):
            validate_payment_event(event)


if __name__ == "__main__":
    unittest.main()

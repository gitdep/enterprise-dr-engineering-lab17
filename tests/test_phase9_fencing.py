from __future__ import annotations
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.phase9.controller import QuorumAuthorityController
from scripts.phase9.fencing import WriteAdmissionGate, WriterClaim
from scripts.phase9.models import QuorumConfig, format_time
from scripts.phase9.store import AuthorityStore, FencingRejected

BASE = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
STAMP = format_time(BASE)


class Phase9FencingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = QuorumConfig(lease_seconds=30, max_clock_skew_seconds=2, max_vote_age_seconds=120)
        self.store = AuthorityStore(Path(self.tmp.name) / "authority.db", self.config)
        self.controller = QuorumAuthorityController(self.store, self.config)
        self.lease = self.controller.elect("A", 1, available_voters=("voter-a", "voter-b"), now=STAMP)
        self.gate = WriteAdmissionGate(self.store)

    def test_current_region_epoch_and_token_are_authorized(self):
        claim = WriterClaim("A", self.lease.epoch, self.lease.fencing_token, "dr_writer_a")
        accepted = self.gate.authorize(claim, now=format_time(BASE + timedelta(seconds=5)))
        self.assertEqual(accepted.lease_id, self.lease.lease_id)

    def test_wrong_region_is_rejected(self):
        claim = WriterClaim("B", self.lease.epoch, self.lease.fencing_token, "dr_writer_b")
        with self.assertRaises(FencingRejected):
            self.gate.authorize(claim, now=STAMP)

    def test_old_epoch_is_rejected_after_new_lease(self):
        claim = WriterClaim("A", self.lease.epoch, self.lease.fencing_token, "dr_writer_a")
        self.controller.elect("B", 2, available_voters=("voter-a", "voter-b"),
                              now=format_time(BASE + timedelta(seconds=32)))
        with self.assertRaises(FencingRejected):
            self.gate.authorize(claim, now=format_time(BASE + timedelta(seconds=33)))

    def test_write_is_denied_inside_clock_skew_margin(self):
        claim = WriterClaim("A", self.lease.epoch, self.lease.fencing_token, "dr_writer_a")
        near_expiry = datetime.fromisoformat(self.lease.expires_at) - timedelta(seconds=2)
        with self.assertRaises(FencingRejected):
            self.gate.authorize(claim, now=format_time(near_expiry))

    def test_expired_lease_is_rejected(self):
        claim = WriterClaim("A", self.lease.epoch, self.lease.fencing_token, "dr_writer_a")
        with self.assertRaises(FencingRejected):
            self.gate.authorize(claim, now=self.lease.expires_at)

    def test_two_observed_writers_fail_closed(self):
        with self.assertRaises(FencingRejected):
            self.controller.validate_writer_observation(("A", "B"), self.lease)

    def test_zero_observed_writers_fail_closed(self):
        with self.assertRaises(FencingRejected):
            self.controller.validate_writer_observation((), self.lease)

    def test_wrong_observed_writer_fails_closed(self):
        with self.assertRaises(FencingRejected):
            self.controller.validate_writer_observation(("B",), self.lease)

    def test_exactly_one_expected_writer_passes(self):
        self.controller.validate_writer_observation(("A",), self.lease)

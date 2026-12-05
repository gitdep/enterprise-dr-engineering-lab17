from __future__ import annotations
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.phase9.controller import QuorumAuthorityController
from scripts.phase9.fencing import WriteAdmissionGate, WriterClaim
from scripts.phase9.models import QuorumConfig, format_time
from scripts.phase9.store import AuthorityStore, AuthorityStoreError, FencingRejected, LeaseConflict, QuorumNotReached, VoteRejected

BASE = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
STAMP = format_time(BASE)


class Phase9AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = QuorumConfig(lease_seconds=30, max_clock_skew_seconds=2, max_vote_age_seconds=120)
        self.store = AuthorityStore(Path(self.tmp.name) / "authority.db", self.config)
        self.controller = QuorumAuthorityController(self.store, self.config)

    def test_majority_of_three_grants_lease(self):
        lease = self.controller.elect("A", 1, available_voters=("voter-a", "voter-b"), now=STAMP)
        self.assertEqual((lease.holder_region, lease.epoch, lease.fencing_token), ("A", 1, 1))
        self.assertEqual(len(lease.voters), 2)

    def test_minority_cannot_grant_lease(self):
        with self.assertRaises(QuorumNotReached):
            self.controller.elect("A", 1, available_voters=("voter-a",), now=STAMP)
        self.assertIsNone(self.store.current_lease())

    def test_voter_cannot_vote_for_two_candidates_in_same_term(self):
        self.store.cast_vote("voter-a", "A", 1, now=STAMP)
        with self.assertRaises(VoteRejected):
            self.store.cast_vote("voter-a", "B", 1, now=STAMP)

    def test_repeated_identical_vote_is_idempotent(self):
        first = self.store.cast_vote("voter-a", "A", 1, now=STAMP)
        second = self.store.cast_vote("voter-a", "A", 1, now=format_time(BASE + timedelta(seconds=1)))
        self.assertEqual(first, second)

    def test_new_lease_waits_until_old_lease_plus_clock_skew(self):
        lease = self.controller.elect("A", 1, available_voters=("voter-a", "voter-b"), now=STAMP)
        at_safe_time = BASE + timedelta(seconds=31)
        with self.assertRaises(LeaseConflict):
            self.controller.elect("B", 2, available_voters=("voter-a", "voter-b"), now=format_time(at_safe_time))
        new_lease = self.controller.elect("B", 2, available_voters=("voter-a", "voter-b"),
                                          now=format_time(BASE + timedelta(seconds=32)))
        self.assertGreater(new_lease.epoch, lease.epoch)

    def test_stale_term_is_rejected(self):
        self.controller.elect("A", 3, available_voters=("voter-a", "voter-b"), now=STAMP)
        with self.assertRaises(VoteRejected):
            self.store.cast_vote("voter-c", "B", 2, now=STAMP)

    def test_configured_voter_roster_cannot_change_on_reopen(self):
        other = QuorumConfig(voter_ids=("x", "y", "z"))
        with self.assertRaises(AuthorityStoreError):
            AuthorityStore(self.store.database, other)

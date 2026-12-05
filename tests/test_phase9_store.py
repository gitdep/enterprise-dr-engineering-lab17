from __future__ import annotations
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from scripts.phase9.models import QuorumConfig, format_time
from scripts.phase9.store import AuthorityStore, AuthorityStoreError


class Phase9StoreTests(unittest.TestCase):
    def test_epoch_and_append_only_journal_survive_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "authority.db"
            config = QuorumConfig()
            store = AuthorityStore(path, config)
            now = format_time(datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc))
            store.cast_vote("voter-a", "A", 1, now=now)
            store.cast_vote("voter-b", "A", 1, now=now)
            lease = store.grant_lease("A", 1, cluster_id="dr-local", now=now)
            before = len(store.list_events())
            reopened = AuthorityStore(path, config)
            self.assertEqual(reopened.current_lease(), lease)
            self.assertEqual(len(reopened.list_events()), before)
            self.assertTrue(reopened.integrity_check()["ok"])

    def test_voter_roster_is_persisted_and_guarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "authority.db"
            AuthorityStore(path, QuorumConfig())
            with self.assertRaises(AuthorityStoreError):
                AuthorityStore(path, QuorumConfig(voter_ids=("one", "two", "three")))

    def test_events_are_ordered_and_append_only_by_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuthorityStore(Path(tmp) / "authority.db")
            now = format_time(datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc))
            store.cast_vote("voter-a", "A", 1, now=now)
            events = store.list_events()
            self.assertEqual([e["sequence"] for e in events], [1])
            self.assertTrue(store.integrity_check()["ok"])

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.phase8.models import Action, ActionStatus, ExecutionStage, WorkflowType
from scripts.phase8.persistence import (
    ActionNotFound,
    DurableWorkflowStore,
    IdempotencyConflict,
    PersistenceError,
    VersionConflict,
    WorkflowNotFound,
)
from scripts.phase8.state_machine import (
    advance_stage,
    create_workflow,
    mark_prepared,
    start_assessment,
    transition_action,
)


class Phase82DurableWorkflowStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "workflow.db"
        self.store = DurableWorkflowStore(self.db)
        self.workflow = create_workflow("wf-82-1", WorkflowType.FAILOVER, "A", "B", now="t0")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_database_uses_wal_and_passes_integrity_check(self):
        result = self.store.integrity_check()
        self.assertTrue(result["ok"])
        self.assertEqual(str(result["journal_mode"]).lower(), "wal")
        self.assertEqual(result["schema_version"], 1)

    def test_create_and_reload_workflow(self):
        self.store.create_workflow(self.workflow)
        loaded = self.store.load_workflow(self.workflow.workflow_id)
        self.assertEqual(loaded, self.workflow)
        events = self.store.list_events(self.workflow.workflow_id)
        self.assertEqual([event["event_type"] for event in events], ["WORKFLOW_CREATED"])
        self.assertEqual(events[0]["sequence"], 1)

    def test_workflow_survives_store_reopen(self):
        self.store.create_workflow(self.workflow)
        reopened = DurableWorkflowStore(self.db)
        self.assertEqual(reopened.load_workflow(self.workflow.workflow_id), self.workflow)

    def test_duplicate_workflow_is_rejected(self):
        self.store.create_workflow(self.workflow)
        with self.assertRaises(PersistenceError):
            self.store.create_workflow(self.workflow)

    def test_save_workflow_updates_state_and_event_atomically(self):
        self.store.create_workflow(self.workflow)
        updated = start_assessment(self.workflow, expected_version=0, now="t1")
        saved = self.store.save_workflow(
            updated, expected_version=0, event_type="ASSESSMENT_STARTED"
        )
        self.assertEqual(self.store.load_workflow("wf-82-1"), saved)
        events = self.store.list_events("wf-82-1")
        self.assertEqual([e["sequence"] for e in events], [1, 2])
        self.assertEqual(events[1]["event_type"], "ASSESSMENT_STARTED")

    def test_stale_workflow_version_is_rejected(self):
        self.store.create_workflow(self.workflow)
        updated = start_assessment(self.workflow, expected_version=0, now="t1")
        self.store.save_workflow(updated, expected_version=0, event_type="ASSESSMENT_STARTED")
        stale_candidate = start_assessment(self.workflow, expected_version=0, now="stale")
        with self.assertRaises(VersionConflict):
            self.store.save_workflow(
                stale_candidate, expected_version=0, event_type="STALE_WRITE"
            )

    def test_workflow_update_and_event_roll_back_together(self):
        self.store.create_workflow(self.workflow)
        updated = start_assessment(self.workflow, expected_version=0, now="t1")
        with patch.object(self.store, "_append_event", side_effect=RuntimeError("injected journal failure")):
            with self.assertRaisesRegex(RuntimeError, "injected journal failure"):
                self.store.save_workflow(updated, expected_version=0, event_type="ASSESSMENT_STARTED")
        self.assertEqual(self.store.load_workflow("wf-82-1"), self.workflow)
        self.assertEqual(len(self.store.list_events("wf-82-1")), 1)

    def test_event_journal_is_append_only(self):
        self.store.create_workflow(self.workflow)
        conn = sqlite3.connect(self.db)
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                conn.execute("UPDATE workflow_events SET event_type='TAMPERED'")
            conn.rollback()
            with self.assertRaisesRegex(sqlite3.IntegrityError, "append-only"):
                conn.execute("DELETE FROM workflow_events")
            conn.rollback()
        finally:
            conn.close()

    def test_action_create_update_and_reload(self):
        self.store.create_workflow(self.workflow)
        action = Action(
            action_id="act-1", workflow_id="wf-82-1", name="freeze_writes",
            stage=ExecutionStage.WRITES_FROZEN, idempotency_key="wf-82-1:freeze:A",
            created_at="t0", updated_at="t0",
        )
        self.store.create_action(action)
        executing = transition_action(action, ActionStatus.EXECUTING, now="t1")
        self.store.save_action(executing, expected_version=0, event_type="ACTION_EXECUTING")
        succeeded = transition_action(
            executing, ActionStatus.SUCCEEDED, result={"simulated": True}, now="t2"
        )
        self.store.save_action(succeeded, expected_version=1, event_type="ACTION_SUCCEEDED")
        self.assertEqual(self.store.load_action("act-1"), succeeded)
        self.assertEqual(self.store.find_action_by_idempotency_key(action.idempotency_key), succeeded)
        events = self.store.list_events("wf-82-1")
        self.assertEqual([e["sequence"] for e in events], [1, 2, 3, 4])

    def test_duplicate_idempotency_key_is_rejected(self):
        self.store.create_workflow(self.workflow)
        first = Action("act-1", "wf-82-1", "freeze", ExecutionStage.WRITES_FROZEN, "same-key")
        second = Action("act-2", "wf-82-1", "freeze-again", ExecutionStage.WRITES_FROZEN, "same-key")
        self.store.create_action(first)
        with self.assertRaises(IdempotencyConflict):
            self.store.create_action(second)
        self.assertEqual(self.store.find_action_by_idempotency_key("same-key").action_id, "act-1")

    def test_action_requires_existing_workflow(self):
        action = Action("act-1", "missing", "freeze", ExecutionStage.WRITES_FROZEN, "key-1")
        with self.assertRaises(PersistenceError):
            self.store.create_action(action)

    def test_stale_action_version_is_rejected(self):
        self.store.create_workflow(self.workflow)
        action = Action("act-1", "wf-82-1", "freeze", ExecutionStage.WRITES_FROZEN, "key-1")
        self.store.create_action(action)
        executing = transition_action(action, ActionStatus.EXECUTING)
        self.store.save_action(executing, expected_version=0, event_type="ACTION_EXECUTING")
        concurrent_candidate = transition_action(action, ActionStatus.EXECUTING, now="stale")
        with self.assertRaises(VersionConflict):
            self.store.save_action(
                concurrent_candidate, expected_version=0, event_type="STALE_ACTION"
            )

    def test_failed_event_append_rolls_back_action_update(self):
        self.store.create_workflow(self.workflow)
        action = Action("act-1", "wf-82-1", "freeze", ExecutionStage.WRITES_FROZEN, "key-1")
        self.store.create_action(action)
        executing = transition_action(action, ActionStatus.EXECUTING)
        with patch.object(self.store, "_append_event", side_effect=RuntimeError("journal unavailable")):
            with self.assertRaisesRegex(RuntimeError, "journal unavailable"):
                self.store.save_action(executing, expected_version=0, event_type="ACTION_EXECUTING")
        self.assertEqual(self.store.load_action("act-1"), action)
        self.assertEqual(len(self.store.list_events("wf-82-1")), 2)

    def test_events_are_returned_in_sequence_and_can_be_paged(self):
        self.store.create_workflow(self.workflow)
        first = start_assessment(self.workflow, now="t1")
        self.store.save_workflow(first, expected_version=0, event_type="ASSESSMENT_STARTED")
        second = mark_prepared(first, now="t2")
        self.store.save_workflow(second, expected_version=1, event_type="WORKFLOW_PREPARED")
        self.assertEqual([e["sequence"] for e in self.store.list_events("wf-82-1")], [1, 2, 3])
        self.assertEqual([e["sequence"] for e in self.store.list_events("wf-82-1", after_sequence=1)], [2, 3])

    def test_unknown_workflow_and_action_raise_specific_errors(self):
        with self.assertRaises(WorkflowNotFound):
            self.store.load_workflow("missing")
        with self.assertRaises(ActionNotFound):
            self.store.load_action("missing")

    def test_non_json_payload_is_rejected_before_state_mutation(self):
        self.store.create_workflow(self.workflow)
        updated = start_assessment(self.workflow, expected_version=0, now="t1")
        with self.assertRaises(PersistenceError):
            self.store.save_workflow(
                updated, expected_version=0, event_type="BAD_PAYLOAD", payload={"bad": object()}
            )
        self.assertEqual(self.store.load_workflow("wf-82-1"), self.workflow)


if __name__ == "__main__":
    unittest.main()

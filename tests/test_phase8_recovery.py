from __future__ import annotations
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from scripts.phase8.models import Action, ActionStatus, ExecutionStage, WorkflowType
from scripts.phase8.persistence import DurableWorkflowStore
from scripts.phase8.recovery import RecoveryManager
from scripts.phase8.state_machine import create_workflow, start_assessment, mark_prepared, transition_action


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "workflow.db"
        self.store = DurableWorkflowStore(self.db)
        self.workflow = mark_prepared(start_assessment(create_workflow("wf-recovery", WorkflowType.FAILOVER, "A", "B")))
        self.store.create_workflow(self.workflow)
        self.action = Action("a-recovery", self.workflow.workflow_id, "freeze_writes",
                             ExecutionStage.WRITES_FROZEN, "wf-recovery:freeze-writes")
        self.store.create_action(self.action)
        executing = transition_action(self.action, ActionStatus.EXECUTING)
        self.store.save_action(executing, expected_version=0, event_type="ACTION_EXECUTING")

    def tearDown(self): self.tmp.cleanup()

    def test_restart_converts_executing_to_unknown_and_fails_closed(self):
        reopened = DurableWorkflowStore(self.db)
        now = datetime.now(timezone.utc).isoformat()
        result = RecoveryManager(reopened, lambda _: {"observed_at": now}).recover("wf-recovery")
        self.assertEqual(reopened.load_action("a-recovery").status, ActionStatus.OUTCOME_UNKNOWN)
        self.assertFalse(result.safe_to_resume)
        self.assertEqual(len(result.recovered_action_ids), 1)

    def test_restart_preserves_durable_workflow_and_journal(self):
        reopened = DurableWorkflowStore(self.db)
        self.assertEqual(reopened.load_workflow("wf-recovery").stage, ExecutionStage.PREPARED)
        self.assertGreaterEqual(len(reopened.list_events("wf-recovery")), 2)

    def test_recovery_does_not_repeat_action(self):
        reopened = DurableWorkflowStore(self.db)
        now = datetime.now(timezone.utc).isoformat()
        RecoveryManager(reopened, lambda _: {"observed_at": now}).recover("wf-recovery")
        self.assertEqual(reopened.load_action("a-recovery").attempts, 1)


    def test_fresh_verified_success_evidence_resolves_unknown_action(self):
        reopened = DurableWorkflowStore(self.db)
        now = datetime.now(timezone.utc).isoformat()
        observations = {
            "observed_at": now,
            "postgres": {"roles": {"A": "PRIMARY", "B": "STANDBY"}, "primary_region": "A"},
            "actions": {"a-recovery": {"observed_outcome": "SUCCEEDED", "verified": True,
                                        "observed_at": now, "side_effects_applied": True}},
        }
        result = RecoveryManager(reopened, lambda _: observations).recover("wf-recovery")
        self.assertEqual(reopened.load_action("a-recovery").status, ActionStatus.SUCCEEDED)
        self.assertTrue(result.safe_to_resume)

    def test_recovery_audit_is_append_only(self):
        reopened = DurableWorkflowStore(self.db)
        now = datetime.now(timezone.utc).isoformat()
        RecoveryManager(reopened, lambda _: {"observed_at": now}).recover("wf-recovery")
        kinds = [e["event_type"] for e in reopened.list_events("wf-recovery")]
        self.assertIn("RECOVERY_OUTCOME_UNKNOWN", kinds)

if __name__ == "__main__": unittest.main()

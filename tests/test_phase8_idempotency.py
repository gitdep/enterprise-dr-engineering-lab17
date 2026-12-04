from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from scripts.phase8.models import Action, ActionStatus, ExecutionStage, WorkflowType
from scripts.phase8.persistence import DurableWorkflowStore, IdempotencyConflict
from scripts.phase8.idempotency import IdempotentActionCoordinator
from scripts.phase8.reconciliation import ActionDisposition, ActionFinding, CheckStatus, ReconciliationReport
from scripts.phase8.state_machine import create_workflow, transition_action


def report_for(action):
    return ReconciliationReport(action.workflow_id, 0, CheckStatus.PASS, True, None, "now", (),
        (ActionFinding(action.action_id, action.idempotency_key, action.status.value,
                       ActionDisposition.NO_ACTION_REQUIRED, None, "terminal action"),))

class IdempotencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.store = DurableWorkflowStore(Path(self.tmp.name)/"w.db")
        self.wf = create_workflow("wf-idem", WorkflowType.FAILOVER, "A", "B"); self.store.create_workflow(self.wf)
        self.action = Action("a-idem", self.wf.workflow_id, "promote_db", ExecutionStage.DB_PROMOTED, "wf-idem:promote-db")
        self.coordinator = IdempotentActionCoordinator(self.store, max_attempts=3)
    def tearDown(self): self.tmp.cleanup()

    def test_duplicate_command_returns_existing_action(self):
        first = self.coordinator.admit(self.action); second = self.coordinator.admit(self.action)
        self.assertTrue(first.created); self.assertFalse(second.created); self.assertEqual(first.action.action_id, second.action.action_id)

    def test_same_key_with_different_identity_is_rejected(self):
        self.coordinator.admit(self.action)
        other = Action("other", self.wf.workflow_id, "switch_router", ExecutionStage.TRAFFIC_COMMITTED, self.action.idempotency_key)
        with self.assertRaises(IdempotencyConflict): self.coordinator.admit(other)

    def test_retry_denied_without_no_side_effect_evidence(self):
        self.coordinator.admit(self.action)
        running = transition_action(self.action, ActionStatus.EXECUTING)
        failed = transition_action(running, ActionStatus.FAILED, error="rejected")
        self.store.save_action(running, expected_version=0, event_type="START")
        failed = self.store.save_action(failed, expected_version=1, event_type="FAILED")
        decision = self.coordinator.retry_decision(failed, report_for(failed))
        self.assertFalse(decision.allowed)

    def test_retry_requires_verified_no_side_effect_and_reuses_same_action(self):
        self.coordinator.admit(self.action)
        running = transition_action(self.action, ActionStatus.EXECUTING)
        self.store.save_action(running, expected_version=0, event_type="START")
        failed = transition_action(running, ActionStatus.FAILED, error="rejected")
        failed = self.store.save_action(failed, expected_version=1, event_type="FAILED")
        self.coordinator.record_retry_safety_evidence(failed, verified=True, side_effects_applied=False, evidence_id="obs-001", observed_at=datetime.now(timezone.utc).isoformat())
        retried = self.coordinator.begin_retry(failed, report_for(failed))
        self.assertEqual(retried.action_id, failed.action_id); self.assertEqual(retried.attempts, 2)
        self.assertEqual(retried.idempotency_key, failed.idempotency_key)


    def test_retry_denied_when_workflow_reconciliation_is_not_safe(self):
        self.coordinator.admit(self.action)
        running = transition_action(self.action, ActionStatus.EXECUTING)
        self.store.save_action(running, expected_version=0, event_type="START")
        failed = transition_action(running, ActionStatus.FAILED, error="rejected")
        failed = self.store.save_action(failed, expected_version=1, event_type="FAILED")
        report = ReconciliationReport(failed.workflow_id, 0, CheckStatus.UNKNOWN, False, None, "now", (),
            (ActionFinding(failed.action_id, failed.idempotency_key, failed.status.value,
                           ActionDisposition.NO_ACTION_REQUIRED, None, "unknown"),))
        self.coordinator.record_retry_safety_evidence(failed, verified=True, side_effects_applied=False,
            evidence_id="obs-002", observed_at=datetime.now(timezone.utc).isoformat())
        self.assertFalse(self.coordinator.retry_decision(failed, report).allowed)

    def test_retry_rejects_unverified_or_side_effect_evidence(self):
        self.coordinator.admit(self.action)
        with self.assertRaises(ValueError): self.coordinator.record_retry_safety_evidence(
            self.action, verified=False, side_effects_applied=False, evidence_id="obs", observed_at=datetime.now(timezone.utc).isoformat())
        with self.assertRaises(ValueError): self.coordinator.record_retry_safety_evidence(
            self.action, verified=True, side_effects_applied=True, evidence_id="obs", observed_at=datetime.now(timezone.utc).isoformat())
        with self.assertRaises(ValueError): self.coordinator.record_retry_safety_evidence(
            self.action, verified=True, side_effects_applied=False, evidence_id="old", observed_at="2020-01-01T00:00:00+00:00")

if __name__ == "__main__": unittest.main()

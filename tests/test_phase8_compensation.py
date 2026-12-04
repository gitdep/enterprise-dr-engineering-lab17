from __future__ import annotations
import unittest
from scripts.phase8.models import Action, ExecutionStage, WorkflowType, WorkflowStatus
from scripts.phase8.compensation import plan_abort_or_compensation
from scripts.phase8.state_machine import create_workflow, start_assessment, mark_prepared, advance_stage

class CompensationTests(unittest.TestCase):
    def test_abort_is_allowed_before_first_side_effect_stage(self):
        wf = mark_prepared(start_assessment(create_workflow("wf-abort", WorkflowType.FAILOVER, "A", "B")))
        updated, plan = plan_abort_or_compensation(wf, [], {}, reason="operator cancelled before execution")
        self.assertEqual(updated.status, WorkflowStatus.ABORTED); self.assertEqual(plan.plan_status, "ABORTED")

    def test_abort_after_side_effect_boundary_is_rejected_as_rollback(self):
        wf = mark_prepared(start_assessment(create_workflow("wf-no-abort", WorkflowType.FAILOVER, "A", "B")))
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.WRITES_FROZEN)
        updated, plan = plan_abort_or_compensation(wf, [], {}, reason="partial failure")
        self.assertEqual(updated.status, WorkflowStatus.RECOVERY_REQUIRED)
        self.assertEqual(plan.plan_status, "RECOVERY_REQUIRED_NO_AUTOMATIC_ROLLBACK")

    def test_compensation_never_executes_even_when_no_side_effect_is_proven(self):
        wf = mark_prepared(start_assessment(create_workflow("wf-comp", WorkflowType.FAILOVER, "A", "B")))
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.WRITES_FROZEN)
        action = Action("a-comp", wf.workflow_id, "freeze", ExecutionStage.WRITES_FROZEN, "wf-comp:freeze")
        _, plan = plan_abort_or_compensation(wf, [action], {"actions": {"a-comp": {
            "verified": True, "side_effects_applied": False}}}, reason="partial failure")
        self.assertEqual(plan.items[0].disposition, "ELIGIBLE_FOR_OPERATOR_REVIEW")
        self.assertIn("NO_AUTOMATIC", plan.plan_status)

if __name__ == "__main__": unittest.main()

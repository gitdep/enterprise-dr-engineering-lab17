from __future__ import annotations

import unittest

from scripts.phase8.models import (
    Action,
    ActionStatus,
    ApprovalStatus,
    ExecutionStage,
    WorkflowStatus,
    WorkflowType,
)
from scripts.phase8.state_machine import (
    ConcurrencyError,
    StateMachineError,
    abort_workflow,
    advance_stage,
    block_resume,
    block_workflow,
    create_workflow,
    mark_prepared,
    record_approval,
    request_approval,
    require_recovery,
    retry_assessment,
    start_assessment,
    transition_action,
)


class Phase81WorkflowModelTests(unittest.TestCase):
    def test_create_workflow_starts_in_created_idle(self):
        wf = create_workflow("wf-1", WorkflowType.FAILOVER, "A", "B", now="t0")
        self.assertEqual(wf.status, WorkflowStatus.CREATED)
        self.assertEqual(wf.stage, ExecutionStage.IDLE)
        self.assertEqual(wf.version, 0)
        self.assertEqual(wf.created_at, "t0")

    def test_create_accepts_string_workflow_type(self):
        wf = create_workflow("wf-1", "FAILBACK", "B", "A")
        self.assertEqual(wf.workflow_type, WorkflowType.FAILBACK)

    def test_create_rejects_unknown_workflow_type(self):
        with self.assertRaisesRegex(StateMachineError, "unsupported workflow type"):
            create_workflow("wf-1", "RESTORE", "A", "B")

    def test_workflow_requires_different_valid_regions(self):
        with self.assertRaisesRegex(ValueError, "must differ"):
            create_workflow("wf-1", "FAILOVER", "A", "A")
        with self.assertRaisesRegex(ValueError, "must be A or B"):
            create_workflow("wf-2", "FAILOVER", "A", "C")

    def test_workflow_to_dict_is_json_friendly(self):
        wf = create_workflow("wf-1", "FAILOVER", "A", "B")
        data = wf.to_dict()
        self.assertEqual(data["status"], "CREATED")
        self.assertEqual(data["stage"], "IDLE")
        self.assertEqual(data["workflow_type"], "FAILOVER")


class Phase81WorkflowTransitionTests(unittest.TestCase):
    def setUp(self):
        self.wf = create_workflow("wf-1", "FAILOVER", "A", "B", now="t0")

    def _to_data_plane_ready(self):
        wf = start_assessment(self.wf)
        wf = mark_prepared(wf)
        for stage in (
            ExecutionStage.WRITES_FROZEN,
            ExecutionStage.SOURCE_FENCED,
            ExecutionStage.DB_PROMOTED,
            ExecutionStage.KAFKA_SWITCHED,
            ExecutionStage.CONSUMER_VERIFIED,
            ExecutionStage.DATA_PLANE_READY,
        ):
            wf = advance_stage(wf, expected_next_stage=stage)
        return wf

    def test_start_assessment_increments_version(self):
        wf = start_assessment(self.wf, expected_version=0, now="t1")
        self.assertEqual(wf.status, WorkflowStatus.ASSESSING)
        self.assertEqual(wf.stage, ExecutionStage.ASSESSING)
        self.assertEqual(wf.version, 1)
        self.assertEqual(wf.updated_at, "t1")

    def test_stale_workflow_version_is_rejected(self):
        with self.assertRaises(ConcurrencyError):
            start_assessment(self.wf, expected_version=7)

    def test_assessment_cannot_start_twice(self):
        wf = start_assessment(self.wf)
        with self.assertRaisesRegex(StateMachineError, "CREATED/IDLE"):
            start_assessment(wf)

    def test_mark_prepared_requires_assessment(self):
        with self.assertRaisesRegex(StateMachineError, "only after ASSESSING"):
            mark_prepared(self.wf)

    def test_stage_cannot_be_skipped(self):
        wf = mark_prepared(start_assessment(self.wf))
        with self.assertRaisesRegex(StateMachineError, "next stage must be WRITES_FROZEN"):
            advance_stage(wf, expected_next_stage=ExecutionStage.DB_PROMOTED)

    def test_full_lifecycle_requires_approval_before_traffic(self):
        wf = self._to_data_plane_ready()
        with self.assertRaisesRegex(StateMachineError, "operator approval"):
            advance_stage(wf, expected_next_stage=ExecutionStage.TRAFFIC_COMMITTED)

        wf = request_approval(wf)
        self.assertEqual(wf.status, WorkflowStatus.WAITING_APPROVAL)
        self.assertEqual(wf.approval_status, ApprovalStatus.PENDING)
        wf = record_approval(
            wf, actor="operator-1", approved=True, reason="data-plane checks verified"
        )
        self.assertEqual(wf.status, WorkflowStatus.RUNNING)
        self.assertEqual(wf.approval_status, ApprovalStatus.APPROVED)
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.TRAFFIC_COMMITTED)
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.OBSERVING)
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.COMPLETED)
        self.assertEqual(wf.status, WorkflowStatus.COMPLETED)
        self.assertEqual(wf.stage, ExecutionStage.COMPLETED)

    def test_rejected_approval_requires_recovery(self):
        wf = request_approval(self._to_data_plane_ready())
        wf = record_approval(
            wf, actor="operator-1", approved=False, reason="target evidence incomplete"
        )
        self.assertEqual(wf.status, WorkflowStatus.RECOVERY_REQUIRED)
        self.assertEqual(wf.approval_status, ApprovalStatus.REJECTED)
        with self.assertRaisesRegex(StateMachineError, "RECOVERY_REQUIRED"):
            advance_stage(wf)

    def test_approval_requires_actor_and_reason(self):
        wf = request_approval(self._to_data_plane_ready())
        with self.assertRaisesRegex(StateMachineError, "actor"):
            record_approval(wf, actor="", approved=True, reason="ok")
        with self.assertRaisesRegex(StateMachineError, "reason"):
            record_approval(wf, actor="operator-1", approved=True, reason="")

    def test_approval_can_only_be_requested_at_data_plane_ready(self):
        wf = start_assessment(self.wf)
        with self.assertRaisesRegex(StateMachineError, "DATA_PLANE_READY"):
            request_approval(wf)

    def test_approval_cannot_be_requested_twice(self):
        wf = request_approval(self._to_data_plane_ready())
        wf = record_approval(
            wf, actor="operator-1", approved=True, reason="approved"
        )
        with self.assertRaisesRegex(StateMachineError, "already been requested"):
            request_approval(wf)

    def test_abort_is_allowed_before_side_effects(self):
        wf = mark_prepared(start_assessment(self.wf))
        wf = abort_workflow(wf, "operator cancelled before execution")
        self.assertEqual(wf.status, WorkflowStatus.ABORTED)

    def test_abort_is_rejected_after_write_freeze_stage(self):
        wf = advance_stage(mark_prepared(start_assessment(self.wf)))
        with self.assertRaisesRegex(StateMachineError, "before WRITES_FROZEN"):
            abort_workflow(wf, "unsafe abort")

    def test_blocked_workflow_can_be_reassessed_before_side_effects(self):
        wf = block_workflow(start_assessment(self.wf), "preflight dependency unavailable")
        wf = retry_assessment(wf)
        self.assertEqual(wf.status, WorkflowStatus.ASSESSING)
        self.assertEqual(wf.stage, ExecutionStage.ASSESSING)

    def test_blocked_workflow_cannot_restart_after_side_effects(self):
        wf = advance_stage(mark_prepared(start_assessment(self.wf)))
        wf = block_workflow(wf, "downstream gate failed")
        self.assertEqual(wf.status, WorkflowStatus.RECOVERY_REQUIRED)
        with self.assertRaisesRegex(StateMachineError, "BLOCKED"):
            retry_assessment(wf)

    def test_uncertain_execution_requires_recovery_and_can_block_resume(self):
        wf = advance_stage(mark_prepared(start_assessment(self.wf)))
        wf = require_recovery(wf, "promotion outcome cannot be determined")
        self.assertEqual(wf.status, WorkflowStatus.RECOVERY_REQUIRED)
        wf = block_resume(wf, "runtime authority evidence is contradictory")
        self.assertEqual(wf.status, WorkflowStatus.RESUME_BLOCKED)
        with self.assertRaisesRegex(StateMachineError, "RESUME_BLOCKED"):
            require_recovery(wf, "do not continue")

    def test_completed_workflow_is_terminal(self):
        wf = self._to_data_plane_ready()
        wf = record_approval(
            request_approval(wf), actor="operator-1", approved=True, reason="approved"
        )
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.TRAFFIC_COMMITTED)
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.OBSERVING)
        wf = advance_stage(wf, expected_next_stage=ExecutionStage.COMPLETED)
        with self.assertRaisesRegex(StateMachineError, "COMPLETED"):
            block_workflow(wf, "late block")


class Phase81ActionTransitionTests(unittest.TestCase):
    def setUp(self):
        self.action = Action(
            action_id="act-1",
            workflow_id="wf-1",
            name="postgres_promote",
            stage=ExecutionStage.DB_PROMOTED,
            idempotency_key="wf-1:postgres-promote:B",
        )

    def test_action_requires_stable_identity_and_idempotency_key(self):
        with self.assertRaisesRegex(ValueError, "idempotency_key"):
            Action("act-2", "wf-1", "promote", ExecutionStage.DB_PROMOTED, "")

    def test_action_execution_increments_attempts(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        self.assertEqual(action.status, ActionStatus.EXECUTING)
        self.assertEqual(action.attempts, 1)
        self.assertEqual(action.version, 1)

    def test_action_success_records_result(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        action = transition_action(
            action, ActionStatus.SUCCEEDED, result={"observed_role": "primary"}
        )
        self.assertEqual(action.status, ActionStatus.SUCCEEDED)
        self.assertEqual(action.result, {"observed_role": "primary"})

    def test_action_unknown_outcome_requires_reconciliation(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        action = transition_action(
            action, ActionStatus.OUTCOME_UNKNOWN, error="controller terminated before ack"
        )
        self.assertEqual(action.status, ActionStatus.OUTCOME_UNKNOWN)
        action = transition_action(action, ActionStatus.RECONCILING)
        action = transition_action(
            action, ActionStatus.SUCCEEDED, result={"observed_role": "primary"}
        )
        self.assertEqual(action.status, ActionStatus.SUCCEEDED)

    def test_unknown_outcome_cannot_be_retried_directly(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        action = transition_action(
            action, ActionStatus.OUTCOME_UNKNOWN, error="ack missing"
        )
        with self.assertRaisesRegex(StateMachineError, "OUTCOME_UNKNOWN -> EXECUTING"):
            transition_action(action, ActionStatus.EXECUTING)

    def test_failed_action_can_enter_retry_attempt_for_phase_85_gate(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        action = transition_action(action, ActionStatus.FAILED, error="command rejected")
        with self.assertRaisesRegex(StateMachineError, "retry authorization"):
            transition_action(action, ActionStatus.EXECUTING)
        retry = transition_action(action, ActionStatus.EXECUTING, retry_authorized=True)
        self.assertEqual(retry.attempts, 2)

    def test_reconciliation_can_require_manual_recovery(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        action = transition_action(action, ActionStatus.OUTCOME_UNKNOWN, error="no ack")
        action = transition_action(action, ActionStatus.RECONCILING)
        action = transition_action(
            action, ActionStatus.RECOVERY_REQUIRED, error="writer authority is ambiguous"
        )
        self.assertEqual(action.status, ActionStatus.RECOVERY_REQUIRED)

    def test_action_rejects_stale_version(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        with self.assertRaises(ConcurrencyError):
            transition_action(action, ActionStatus.SUCCEEDED, expected_version=0)

    def test_executing_action_requires_explicit_outcome(self):
        action = transition_action(self.action, ActionStatus.EXECUTING)
        with self.assertRaisesRegex(StateMachineError, "OUTCOME_UNKNOWN requires"):
            transition_action(action, ActionStatus.OUTCOME_UNKNOWN)


if __name__ == "__main__":
    unittest.main()

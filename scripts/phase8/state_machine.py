"""Pure transition logic for Phase 8.1.

No infrastructure commands or persistence are performed here. Every
transition returns a new immutable model and increments its version.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .models import (
    Action,
    ActionStatus,
    ApprovalStatus,
    ExecutionStage,
    Workflow,
    WorkflowStatus,
    WorkflowType,
    utc_now,
)


class StateMachineError(ValueError):
    """A requested workflow or action transition is not safe or allowed."""


class ConcurrencyError(StateMachineError):
    """The caller's expected version does not match the current model version."""


_STAGE_ORDER = (
    ExecutionStage.IDLE,
    ExecutionStage.ASSESSING,
    ExecutionStage.PREPARED,
    ExecutionStage.WRITES_FROZEN,
    ExecutionStage.SOURCE_FENCED,
    ExecutionStage.DB_PROMOTED,
    ExecutionStage.KAFKA_SWITCHED,
    ExecutionStage.CONSUMER_VERIFIED,
    ExecutionStage.DATA_PLANE_READY,
    ExecutionStage.TRAFFIC_COMMITTED,
    ExecutionStage.OBSERVING,
    ExecutionStage.COMPLETED,
)

_NEXT_STAGE = {current: following for current, following in zip(_STAGE_ORDER, _STAGE_ORDER[1:])}
_PRE_SIDE_EFFECT_STAGES = {
    ExecutionStage.IDLE,
    ExecutionStage.ASSESSING,
    ExecutionStage.PREPARED,
}
_TERMINAL_WORKFLOW_STATUSES = {
    WorkflowStatus.COMPLETED,
    WorkflowStatus.ABORTED,
    WorkflowStatus.RESUME_BLOCKED,
}

_ACTION_TRANSITIONS = {
    ActionStatus.PENDING: {ActionStatus.EXECUTING},
    ActionStatus.EXECUTING: {
        ActionStatus.SUCCEEDED,
        ActionStatus.FAILED,
        ActionStatus.OUTCOME_UNKNOWN,
    },
    ActionStatus.OUTCOME_UNKNOWN: {ActionStatus.RECONCILING},
    ActionStatus.RECONCILING: {
        ActionStatus.SUCCEEDED,
        ActionStatus.FAILED,
        ActionStatus.RECOVERY_REQUIRED,
    },
    ActionStatus.SUCCEEDED: set(),
    # A failed action may be retried only by Phase 8.5 after fresh evidence
    # proves no side effects were applied and the retry budget allows it.
    ActionStatus.FAILED: {ActionStatus.EXECUTING},
    ActionStatus.RECOVERY_REQUIRED: set(),
}


def create_workflow(
    workflow_id: str,
    workflow_type: WorkflowType | str,
    source_region: str,
    target_region: str,
    *,
    now: str | None = None,
) -> Workflow:
    """Create a validated workflow in CREATED/IDLE state."""
    try:
        operation = WorkflowType(workflow_type)
    except ValueError as exc:
        raise StateMachineError(f"unsupported workflow type: {workflow_type}") from exc
    timestamp = now or utc_now()
    return Workflow(
        workflow_id=workflow_id,
        workflow_type=operation,
        source_region=source_region,
        target_region=target_region,
        created_at=timestamp,
        updated_at=timestamp,
    )


def _check_version(actual: int, expected: int | None) -> None:
    if expected is not None and actual != expected:
        raise ConcurrencyError(
            f"stale version: expected {expected}, current version is {actual}"
        )


def _workflow_update(
    workflow: Workflow,
    *,
    now: str | None = None,
    **changes: Any,
) -> Workflow:
    return replace(
        workflow,
        version=workflow.version + 1,
        updated_at=now or utc_now(),
        **changes,
    )


def start_assessment(
    workflow: Workflow,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status is not WorkflowStatus.CREATED or workflow.stage is not ExecutionStage.IDLE:
        raise StateMachineError("assessment can start only from CREATED/IDLE")
    return _workflow_update(
        workflow,
        now=now,
        status=WorkflowStatus.ASSESSING,
        stage=ExecutionStage.ASSESSING,
        reason=None,
    )


def mark_prepared(
    workflow: Workflow,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status is not WorkflowStatus.ASSESSING or workflow.stage is not ExecutionStage.ASSESSING:
        raise StateMachineError("workflow can be PREPARED only after ASSESSING")
    return _workflow_update(
        workflow,
        now=now,
        status=WorkflowStatus.PREPARED,
        stage=ExecutionStage.PREPARED,
        reason=None,
    )


def advance_stage(
    workflow: Workflow,
    *,
    expected_next_stage: ExecutionStage | str | None = None,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    """Advance exactly one stage; skipping stages is always rejected."""
    _check_version(workflow.version, expected_version)
    if workflow.status in _TERMINAL_WORKFLOW_STATUSES:
        raise StateMachineError(f"cannot advance a {workflow.status.value} workflow")
    if workflow.status in {
        WorkflowStatus.BLOCKED,
        WorkflowStatus.RECOVERY_REQUIRED,
        WorkflowStatus.RESUME_BLOCKED,
        WorkflowStatus.WAITING_APPROVAL,
    }:
        raise StateMachineError(f"cannot advance while workflow status is {workflow.status.value}")

    following = _NEXT_STAGE.get(workflow.stage)
    if following is None:
        raise StateMachineError(f"no stage follows {workflow.stage.value}")
    if expected_next_stage is not None:
        try:
            requested = ExecutionStage(expected_next_stage)
        except ValueError as exc:
            raise StateMachineError(f"unsupported execution stage: {expected_next_stage}") from exc
        if requested is not following:
            raise StateMachineError(
                f"invalid stage transition {workflow.stage.value} -> {requested.value}; "
                f"next stage must be {following.value}"
            )

    if workflow.stage is ExecutionStage.PREPARED:
        if workflow.status is not WorkflowStatus.PREPARED:
            raise StateMachineError("execution can start only from PREPARED")
        new_status = WorkflowStatus.RUNNING
    elif workflow.stage is ExecutionStage.DATA_PLANE_READY:
        if workflow.approval_status is not ApprovalStatus.APPROVED:
            raise StateMachineError("operator approval is required before traffic commit")
        if workflow.status is not WorkflowStatus.RUNNING:
            raise StateMachineError("traffic commit requires RUNNING status after approval")
        new_status = WorkflowStatus.RUNNING
    elif following is ExecutionStage.OBSERVING:
        if workflow.status is not WorkflowStatus.RUNNING:
            raise StateMachineError("observation can start only after traffic commit")
        new_status = WorkflowStatus.OBSERVING
    elif following is ExecutionStage.COMPLETED:
        if workflow.status is not WorkflowStatus.OBSERVING:
            raise StateMachineError("workflow can complete only after OBSERVING")
        new_status = WorkflowStatus.COMPLETED
    else:
        if workflow.status is not WorkflowStatus.RUNNING:
            raise StateMachineError("execution stage advancement requires RUNNING status")
        new_status = WorkflowStatus.RUNNING

    return _workflow_update(
        workflow,
        now=now,
        status=new_status,
        stage=following,
        reason=None,
    )


def request_approval(
    workflow: Workflow,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status is not WorkflowStatus.RUNNING or workflow.stage is not ExecutionStage.DATA_PLANE_READY:
        raise StateMachineError("operator approval can be requested only at DATA_PLANE_READY")
    if workflow.approval_status is not ApprovalStatus.NOT_REQUESTED:
        raise StateMachineError("operator approval has already been requested or decided")
    return _workflow_update(
        workflow,
        now=now,
        status=WorkflowStatus.WAITING_APPROVAL,
        approval_status=ApprovalStatus.PENDING,
        approval_actor=None,
        approval_reason=None,
    )


def record_approval(
    workflow: Workflow,
    *,
    actor: str,
    approved: bool,
    reason: str,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status is not WorkflowStatus.WAITING_APPROVAL:
        raise StateMachineError("approval decision requires WAITING_APPROVAL status")
    if not actor or not actor.strip():
        raise StateMachineError("approval actor must be provided")
    if not reason or not reason.strip():
        raise StateMachineError("approval reason must be provided")
    if workflow.approval_status is not ApprovalStatus.PENDING:
        raise StateMachineError("approval decision requires PENDING approval status")
    return _workflow_update(
        workflow,
        now=now,
        status=WorkflowStatus.RUNNING if approved else WorkflowStatus.RECOVERY_REQUIRED,
        approval_status=ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED,
        approval_actor=actor,
        approval_reason=reason,
        reason=None if approved else (
            f"approval rejected by {actor}: {reason}; traffic cutover was not executed"
        ),
    )


def block_workflow(
    workflow: Workflow,
    reason: str,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status in _TERMINAL_WORKFLOW_STATUSES:
        raise StateMachineError(f"cannot block a {workflow.status.value} workflow")
    if not reason or not reason.strip():
        raise StateMachineError("blocked workflow requires a reason")
    # Before the first side-effect stage, BLOCKED can be re-assessed. After
    # writes are frozen/fencing begins, a generic block is not enough: the
    # workflow must enter RECOVERY_REQUIRED and reconcile observed state.
    target_status = (
        WorkflowStatus.BLOCKED
        if workflow.stage in _PRE_SIDE_EFFECT_STAGES
        else WorkflowStatus.RECOVERY_REQUIRED
    )
    return _workflow_update(workflow, now=now, status=target_status, reason=reason)


def abort_workflow(
    workflow: Workflow,
    reason: str,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status in _TERMINAL_WORKFLOW_STATUSES:
        raise StateMachineError(f"cannot abort a {workflow.status.value} workflow")
    if workflow.stage not in _PRE_SIDE_EFFECT_STAGES:
        raise StateMachineError(
            "abort is allowed only before WRITES_FROZEN; later stages require recovery/compensation"
        )
    if not reason or not reason.strip():
        raise StateMachineError("aborted workflow requires a reason")
    return _workflow_update(workflow, now=now, status=WorkflowStatus.ABORTED, reason=reason)


def require_recovery(
    workflow: Workflow,
    reason: str,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status in _TERMINAL_WORKFLOW_STATUSES:
        raise StateMachineError(f"cannot require recovery for a {workflow.status.value} workflow")
    if not reason or not reason.strip():
        raise StateMachineError("RECOVERY_REQUIRED requires an explicit reason")
    return _workflow_update(
        workflow, now=now, status=WorkflowStatus.RECOVERY_REQUIRED, reason=reason
    )


def block_resume(
    workflow: Workflow,
    reason: str,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    _check_version(workflow.version, expected_version)
    if workflow.status is not WorkflowStatus.RECOVERY_REQUIRED:
        raise StateMachineError("RESUME_BLOCKED can be entered only from RECOVERY_REQUIRED")
    if not reason or not reason.strip():
        raise StateMachineError("RESUME_BLOCKED requires an explicit reason")
    return _workflow_update(
        workflow, now=now, status=WorkflowStatus.RESUME_BLOCKED, reason=reason
    )


def retry_assessment(
    workflow: Workflow,
    *,
    expected_version: int | None = None,
    now: str | None = None,
) -> Workflow:
    """Re-assess a blocked workflow only if no write/fencing side effect began."""
    _check_version(workflow.version, expected_version)
    if workflow.status is not WorkflowStatus.BLOCKED:
        raise StateMachineError("re-assessment requires BLOCKED status")
    if workflow.stage not in _PRE_SIDE_EFFECT_STAGES:
        raise StateMachineError("cannot re-assess after side effects; reconciliation is required")
    return _workflow_update(
        workflow,
        now=now,
        status=WorkflowStatus.ASSESSING,
        stage=ExecutionStage.ASSESSING,
        reason=None,
        approval_status=ApprovalStatus.NOT_REQUESTED,
        approval_actor=None,
        approval_reason=None,
    )


def transition_action(
    action: Action,
    target: ActionStatus | str,
    *,
    expected_version: int | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    now: str | None = None,
    retry_authorized: bool = False,
) -> Action:
    """Apply one safe action-state transition.

    Failed actions are terminal in Phase 8.1. Retry policy is deliberately
    deferred to Phase 8.5, where idempotency and retry safety are implemented.
    """
    _check_version(action.version, expected_version)
    try:
        requested = ActionStatus(target)
    except ValueError as exc:
        raise StateMachineError(f"unsupported action status: {target}") from exc
    allowed = _ACTION_TRANSITIONS[action.status]
    if action.status is ActionStatus.FAILED and requested is ActionStatus.EXECUTING and not retry_authorized:
        raise StateMachineError("FAILED -> EXECUTING requires Phase 8.5 retry authorization")
    if requested not in allowed:
        raise StateMachineError(
            f"invalid action transition {action.status.value} -> {requested.value}"
        )
    if requested in {ActionStatus.FAILED, ActionStatus.OUTCOME_UNKNOWN, ActionStatus.RECOVERY_REQUIRED}:
        if not error or not error.strip():
            raise StateMachineError(f"{requested.value} requires an error/reason")
    if requested is ActionStatus.SUCCEEDED and error:
        raise StateMachineError("a successful action cannot carry an error")
    return replace(
        action,
        status=requested,
        attempts=action.attempts + (1 if requested is ActionStatus.EXECUTING else 0),
        version=action.version + 1,
        result=result if requested is ActionStatus.SUCCEEDED else action.result,
        error=error if requested in {
            ActionStatus.FAILED,
            ActionStatus.OUTCOME_UNKNOWN,
            ActionStatus.RECOVERY_REQUIRED,
        } else None,
        updated_at=now or utc_now(),
    )

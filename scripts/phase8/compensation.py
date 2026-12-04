"""Explicit abort/rollback/compensation planning for Phase 8.6.

No compensation is executed automatically. Post-side-effect states are
preserved and escalated unless a separately reviewed policy marks an action
as reversible and supplies fresh proof that it is safe.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .models import Action, ExecutionStage, Workflow, WorkflowStatus
from .state_machine import abort_workflow, block_workflow


@dataclass(frozen=True)
class CompensationItem:
    action_id: str
    action_name: str
    disposition: str
    reason: str


@dataclass(frozen=True)
class CompensationPlan:
    workflow_id: str
    workflow_status: str
    plan_status: str
    items: tuple[CompensationItem, ...]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"workflow_id": self.workflow_id, "workflow_status": self.workflow_status,
                "plan_status": self.plan_status, "reason": self.reason,
                "items": [item.__dict__ for item in self.items]}


def plan_abort_or_compensation(workflow: Workflow, actions: Sequence[Action],
                               observations: Mapping[str, Any], *, reason: str) -> tuple[Workflow, CompensationPlan]:
    if not reason.strip():
        raise ValueError("reason is required")
    pre_side_effect = workflow.stage in {ExecutionStage.IDLE, ExecutionStage.ASSESSING, ExecutionStage.PREPARED}
    if pre_side_effect:
        aborted = abort_workflow(workflow, reason, expected_version=workflow.version)
        items = tuple(CompensationItem(a.action_id, a.name, "NOT_REQUIRED", "no execution side effect stage entered")
                      for a in actions)
        return aborted, CompensationPlan(workflow.workflow_id, aborted.status.value, "ABORTED", items, reason)

    evidence = observations.get("actions", {}) if isinstance(observations, Mapping) else {}
    items: list[CompensationItem] = []
    for action in actions:
        item = evidence.get(action.action_id, {}) if isinstance(evidence, Mapping) else {}
        verified = isinstance(item, Mapping) and item.get("verified") is True
        no_effect = verified and item.get("side_effects_applied") is False
        # Even when an action had no side effect, the workflow's data-plane
        # state may already have crossed an irreversible boundary. Do not
        # infer that the entire DR operation can be rolled back.
        disposition = "ELIGIBLE_FOR_OPERATOR_REVIEW" if no_effect else "MANUAL_RECOVERY_REQUIRED"
        why = "fresh no-side-effect evidence supplied; still requires explicit review" if no_effect else \
              "side effects or their absence are not independently proven"
        items.append(CompensationItem(action.action_id, action.name, disposition, why))
    blocked = block_workflow(workflow, reason, expected_version=workflow.version)
    return blocked, CompensationPlan(workflow.workflow_id, blocked.status.value,
                                     "RECOVERY_REQUIRED_NO_AUTOMATIC_ROLLBACK", tuple(items),
                                     "preserve current writer and traffic state; require operator-led recovery")

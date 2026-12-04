"""Crash/restart recovery for the local DR workflow controller.

This module never executes infrastructure operations. It converts persisted
EXECUTING actions to OUTCOME_UNKNOWN, reconciles them against fresh evidence,
and only reports whether the workflow may be resumed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .models import Action, ActionStatus
from .persistence import DurableWorkflowStore
from .reconciliation import ActionDisposition, ReconciliationPolicy, ReconciliationReport, reconcile_workflow
from .state_machine import transition_action


@dataclass(frozen=True)
class RecoveryResult:
    workflow_id: str
    action_count: int
    recovered_action_ids: tuple[str, ...]
    report: ReconciliationReport

    @property
    def safe_to_resume(self) -> bool:
        return self.report.safe_to_resume

    def to_dict(self) -> dict[str, Any]:
        return {"workflow_id": self.workflow_id, "action_count": self.action_count,
                "recovered_action_ids": list(self.recovered_action_ids),
                "safe_to_resume": self.safe_to_resume, "reconciliation": self.report.to_dict()}


class RecoveryManager:
    def __init__(self, store: DurableWorkflowStore,
                 observation_provider: Callable[[str], Mapping[str, Any]],
                 policy: ReconciliationPolicy | None = None):
        self.store = store
        self.observation_provider = observation_provider
        self.policy = policy or ReconciliationPolicy()

    def _load_actions(self, workflow_id: str) -> list[Action]:
        # The append-only journal is the index; no schema migration is needed.
        events = self.store.list_events(workflow_id)
        action_ids = dict.fromkeys(
            e["aggregate_id"] for e in events if e.get("aggregate_type") == "ACTION"
        )
        return [self.store.load_action(action_id) for action_id in action_ids]

    def recover(self, workflow_id: str) -> RecoveryResult:
        workflow = self.store.load_workflow(workflow_id)
        actions = self._load_actions(workflow_id)
        recovered: list[str] = []
        for action in actions:
            if action.status is ActionStatus.EXECUTING:
                unknown = transition_action(
                    action, ActionStatus.OUTCOME_UNKNOWN,
                    expected_version=action.version,
                    error="controller restarted while action was EXECUTING; outcome must be reconciled",
                )
                self.store.save_action(
                    unknown, expected_version=action.version,
                    event_type="RECOVERY_OUTCOME_UNKNOWN",
                    payload={"reason": "process_restart", "automatic_retry": False},
                )
                recovered.append(action.action_id)

        observations = self.observation_provider(workflow_id)
        actions = self._load_actions(workflow_id)
        report = reconcile_workflow(workflow, observations, actions=actions, policy=self.policy)

        # Apply only evidence-backed terminal outcomes. The reconciliation
        # engine is read-only; this adapter persists its explicit findings.
        by_id = {a.action_id: a for a in actions}
        for finding in report.action_findings:
            action = by_id.get(finding.action_id)
            if action is None or action.status not in {ActionStatus.OUTCOME_UNKNOWN, ActionStatus.RECONCILING}:
                continue
            if finding.disposition not in {ActionDisposition.CONFIRM_SUCCEEDED, ActionDisposition.CONFIRM_FAILED}:
                continue
            reconciling = action if action.status is ActionStatus.RECONCILING else transition_action(
                action, ActionStatus.RECONCILING, expected_version=action.version
            )
            if reconciling is not action:
                self.store.save_action(reconciling, expected_version=action.version,
                                       event_type="ACTION_RECONCILING",
                                       payload={"source": "restart_reconciliation"})
            terminal = transition_action(
                reconciling,
                ActionStatus.SUCCEEDED if finding.disposition is ActionDisposition.CONFIRM_SUCCEEDED else ActionStatus.FAILED,
                expected_version=reconciling.version,
                result={"reconciled": True, "observed_outcome": finding.observed_outcome}
                if finding.disposition is ActionDisposition.CONFIRM_SUCCEEDED else None,
                error="reconciled failure; evidence confirms no side effects"
                if finding.disposition is ActionDisposition.CONFIRM_FAILED else None,
            )
            self.store.save_action(terminal, expected_version=reconciling.version,
                                   event_type="ACTION_OUTCOME_RECONCILED",
                                   payload={"disposition": finding.disposition.value})

        final_actions = self._load_actions(workflow_id)
        final_report = reconcile_workflow(workflow, observations, actions=final_actions, policy=self.policy)
        return RecoveryResult(workflow_id, len(final_actions), tuple(recovered), final_report)

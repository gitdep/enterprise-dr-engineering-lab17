"""Idempotent action admission and evidence-gated retry policy for Phase 8.5."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .models import Action, ActionStatus
from .persistence import DurableWorkflowStore, IdempotencyConflict
from .reconciliation import ActionDisposition, CheckStatus, ReconciliationReport
from .state_machine import transition_action


@dataclass(frozen=True)
class ActionAdmission:
    action: Action
    created: bool


@dataclass(frozen=True)
class RetryDecision:
    allowed: bool
    action_id: str
    attempt: int
    reason: str


class IdempotentActionCoordinator:
    """Coordinates durable action identity; it deliberately has no infra executor."""
    def __init__(self, store: DurableWorkflowStore, max_attempts: int = 3):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self.store = store
        self.max_attempts = max_attempts

    def admit(self, action: Action) -> ActionAdmission:
        existing = self.store.find_action_by_idempotency_key(action.idempotency_key)
        if existing is not None:
            if (existing.workflow_id, existing.name, existing.stage) != (action.workflow_id, action.name, action.stage):
                raise IdempotencyConflict("idempotency key is already bound to a different action identity")
            return ActionAdmission(existing, False)
        return ActionAdmission(self.store.create_action(action), True)

    def retry_decision(self, action: Action, report: ReconciliationReport) -> RetryDecision:
        if not report.safe_to_resume or report.overall_status is not CheckStatus.PASS:
            return RetryDecision(False, action.action_id, action.attempts, "workflow reconciliation is not PASS/safe-to-resume")
        if action.status is not ActionStatus.FAILED:
            return RetryDecision(False, action.action_id, action.attempts, "only FAILED actions can be considered")
        if action.attempts >= self.max_attempts:
            return RetryDecision(False, action.action_id, action.attempts, "maximum attempts reached")
        finding = next((f for f in report.action_findings if f.action_id == action.action_id), None)
        if finding is None or finding.disposition is not ActionDisposition.NO_ACTION_REQUIRED:
            return RetryDecision(False, action.action_id, action.attempts, "reconciliation did not clear the action")
        # A terminal FAILED action alone is not enough: the event journal must
        # contain fresh, verified proof that no side effect was applied.
        events = self.store.list_events(action.workflow_id)
        proof = any(
            e.get("aggregate_id") == action.action_id
            and e.get("event_type") == "RETRY_SAFETY_CONFIRMED"
            and e.get("payload", {}).get("side_effects_applied") is False
            and e.get("payload", {}).get("verified") is True
            for e in events
        )
        if not proof:
            return RetryDecision(False, action.action_id, action.attempts,
                                 "fresh verified no-side-effect evidence has not been recorded")
        return RetryDecision(True, action.action_id, action.attempts + 1, "retry is evidence-gated and within policy")

    def record_retry_safety_evidence(self, action: Action, *, verified: bool,
                                     side_effects_applied: bool, evidence_id: str,
                                     observed_at: str, max_age_seconds: int = 300) -> None:
        if not verified or side_effects_applied or not evidence_id.strip():
            raise ValueError("retry safety requires verified evidence proving no side effects")
        try:
            observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise ValueError("retry safety evidence requires an ISO-8601 timestamp") from exc
        if observed.tzinfo is None:
            raise ValueError("retry safety evidence timestamp must include timezone")
        age = (datetime.now(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds()
        if age < -30 or age > max_age_seconds:
            raise ValueError("retry safety evidence is stale or outside allowed clock skew")
        # Append-only evidence event: no action state is changed here.
        self.store.append_event(action.workflow_id, "ACTION", action.action_id,
                                "RETRY_SAFETY_CONFIRMED", {
                                    "verified": True, "side_effects_applied": False,
                                    "evidence_id": evidence_id, "observed_at": observed_at,
                                })

    def begin_retry(self, action: Action, report: ReconciliationReport) -> Action:
        decision = self.retry_decision(action, report)
        if not decision.allowed:
            raise RuntimeError(decision.reason)
        executing = transition_action(action, ActionStatus.EXECUTING, expected_version=action.version, retry_authorized=True)
        return self.store.save_action(executing, expected_version=action.version,
                                      event_type="ACTION_RETRY_STARTED",
                                      payload={"attempt": decision.attempt,
                                               "idempotency_key": action.idempotency_key})

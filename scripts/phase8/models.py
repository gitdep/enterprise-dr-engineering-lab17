"""Typed domain models for the local DR workflow state machine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class WorkflowType(str, Enum):
    FAILOVER = "FAILOVER"
    FAILBACK = "FAILBACK"


class WorkflowStatus(str, Enum):
    CREATED = "CREATED"
    ASSESSING = "ASSESSING"
    PREPARED = "PREPARED"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    OBSERVING = "OBSERVING"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    ABORTED = "ABORTED"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"
    RESUME_BLOCKED = "RESUME_BLOCKED"


class ExecutionStage(str, Enum):
    IDLE = "IDLE"
    ASSESSING = "ASSESSING"
    PREPARED = "PREPARED"
    WRITES_FROZEN = "WRITES_FROZEN"
    SOURCE_FENCED = "SOURCE_FENCED"
    DB_PROMOTED = "DB_PROMOTED"
    KAFKA_SWITCHED = "KAFKA_SWITCHED"
    CONSUMER_VERIFIED = "CONSUMER_VERIFIED"
    DATA_PLANE_READY = "DATA_PLANE_READY"
    TRAFFIC_COMMITTED = "TRAFFIC_COMMITTED"
    OBSERVING = "OBSERVING"
    COMPLETED = "COMPLETED"


class ApprovalStatus(str, Enum):
    NOT_REQUESTED = "NOT_REQUESTED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ActionStatus(str, Enum):
    PENDING = "PENDING"
    EXECUTING = "EXECUTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
    RECONCILING = "RECONCILING"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"


def utc_now() -> str:
    """Return an aware UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Workflow:
    """A single failover or failback orchestration instance.

    ``version`` is an in-memory optimistic-concurrency token in Phase 8.1.
    Phase 8.2 will persist and enforce it transactionally.
    """

    workflow_id: str
    workflow_type: WorkflowType
    source_region: str
    target_region: str
    status: WorkflowStatus = WorkflowStatus.CREATED
    stage: ExecutionStage = ExecutionStage.IDLE
    approval_status: ApprovalStatus = ApprovalStatus.NOT_REQUESTED
    approval_actor: str | None = None
    approval_reason: str | None = None
    reason: str | None = None
    version: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if not self.workflow_id or not self.workflow_id.strip():
            raise ValueError("workflow_id must be a non-empty string")
        if self.source_region not in {"A", "B"}:
            raise ValueError("source_region must be A or B")
        if self.target_region not in {"A", "B"}:
            raise ValueError("target_region must be A or B")
        if self.source_region == self.target_region:
            raise ValueError("source_region and target_region must differ")
        if self.version < 0:
            raise ValueError("version must be non-negative")
        if not isinstance(self.workflow_type, WorkflowType):
            raise ValueError("workflow_type must be a WorkflowType")
        if not isinstance(self.status, WorkflowStatus):
            raise ValueError("status must be a WorkflowStatus")
        if not isinstance(self.stage, ExecutionStage):
            raise ValueError("stage must be an ExecutionStage")
        if not isinstance(self.approval_status, ApprovalStatus):
            raise ValueError("approval_status must be an ApprovalStatus")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible snapshot; persistence is added in Phase 8.2."""
        return {
            "workflow_id": self.workflow_id,
            "workflow_type": self.workflow_type.value,
            "source_region": self.source_region,
            "target_region": self.target_region,
            "status": self.status.value,
            "stage": self.stage.value,
            "approval_status": self.approval_status.value,
            "approval_actor": self.approval_actor,
            "approval_reason": self.approval_reason,
            "reason": self.reason,
            "version": self.version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class Action:
    """One named side effect within a workflow.

    An action has a stable idempotency key. Phase 8.1 models its lifecycle;
    execution, retries, and durable deduplication are implemented later.
    """

    action_id: str
    workflow_id: str
    name: str
    stage: ExecutionStage
    idempotency_key: str
    status: ActionStatus = ActionStatus.PENDING
    attempts: int = 0
    version: int = 0
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        for field_name in ("action_id", "workflow_id", "name", "idempotency_key"):
            value = getattr(self, field_name)
            if not value or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")
        if self.stage in {ExecutionStage.IDLE, ExecutionStage.COMPLETED}:
            raise ValueError("action stage must identify an executable workflow stage")
        if self.attempts < 0 or self.version < 0:
            raise ValueError("attempts and version must be non-negative")
        if not isinstance(self.stage, ExecutionStage):
            raise ValueError("stage must be an ExecutionStage")
        if not isinstance(self.status, ActionStatus):
            raise ValueError("status must be an ActionStatus")

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "workflow_id": self.workflow_id,
            "name": self.name,
            "stage": self.stage.value,
            "idempotency_key": self.idempotency_key,
            "status": self.status.value,
            "attempts": self.attempts,
            "version": self.version,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

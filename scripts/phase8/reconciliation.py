"""Read-only desired-vs-observed reconciliation for Phase 8 local DR workflows."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Sequence

from .models import Action, ActionStatus, ApprovalStatus, ExecutionStage, Workflow


class ReconciliationError(ValueError):
    """Invalid reconciliation input."""


class CheckStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class ActionDisposition(str, Enum):
    NO_ACTION_REQUIRED = "NO_ACTION_REQUIRED"
    CONFIRM_SUCCEEDED = "CONFIRM_SUCCEEDED"
    CONFIRM_FAILED = "CONFIRM_FAILED"
    MANUAL_RECOVERY = "MANUAL_RECOVERY"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


@dataclass(frozen=True)
class ReconciliationPolicy:
    max_observation_age_seconds: int = 300
    max_clock_skew_seconds: int = 30
    max_wal_lag_bytes: int = 0
    require_mm2_when_source_available: bool = True
    expected_consumer_probe_metrics: str = "1|1"

    def __post_init__(self) -> None:
        if self.max_observation_age_seconds <= 0 or self.max_clock_skew_seconds < 0 or self.max_wal_lag_bytes < 0:
            raise ValueError("invalid reconciliation policy thresholds")


@dataclass(frozen=True)
class ReconciliationCheck:
    name: str
    status: CheckStatus
    expected: Any
    observed: Any
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status.value, "expected": self.expected,
                "observed": self.observed, "reason": self.reason}


@dataclass(frozen=True)
class ActionFinding:
    action_id: str
    idempotency_key: str
    current_status: str
    disposition: ActionDisposition
    observed_outcome: str | None
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"action_id": self.action_id, "idempotency_key": self.idempotency_key,
                "current_status": self.current_status, "disposition": self.disposition.value,
                "observed_outcome": self.observed_outcome, "reason": self.reason}


@dataclass(frozen=True)
class ReconciliationReport:
    workflow_id: str
    workflow_version: int
    overall_status: CheckStatus
    safe_to_resume: bool
    observed_at: str | None
    checked_at: str
    checks: tuple[ReconciliationCheck, ...]
    action_findings: tuple[ActionFinding, ...]

    @property
    def drift(self) -> list[str]:
        return [c.name for c in self.checks if c.status is CheckStatus.FAIL]

    @property
    def unknowns(self) -> list[str]:
        return [c.name for c in self.checks if c.status is CheckStatus.UNKNOWN]

    def to_dict(self) -> dict[str, Any]:
        return {"workflow_id": self.workflow_id, "workflow_version": self.workflow_version,
                "overall_status": self.overall_status.value, "safe_to_resume": self.safe_to_resume,
                "observed_at": self.observed_at, "checked_at": self.checked_at,
                "drift": self.drift, "unknowns": self.unknowns,
                "checks": [c.to_dict() for c in self.checks],
                "action_findings": [a.to_dict() for a in self.action_findings]}


_STAGE_ORDER = (
    ExecutionStage.IDLE, ExecutionStage.ASSESSING, ExecutionStage.PREPARED,
    ExecutionStage.WRITES_FROZEN, ExecutionStage.SOURCE_FENCED, ExecutionStage.DB_PROMOTED,
    ExecutionStage.KAFKA_SWITCHED, ExecutionStage.CONSUMER_VERIFIED,
    ExecutionStage.DATA_PLANE_READY, ExecutionStage.TRAFFIC_COMMITTED,
    ExecutionStage.OBSERVING, ExecutionStage.COMPLETED,
)
_STAGE_INDEX = {stage: idx for idx, stage in enumerate(_STAGE_ORDER)}
_IN_FLIGHT = {ActionStatus.EXECUTING, ActionStatus.OUTCOME_UNKNOWN, ActionStatus.RECONCILING}


def _parse_time(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ReconciliationError(f"{field_name} must be a non-empty ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReconciliationError(f"{field_name} is not valid ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ReconciliationError(f"{field_name} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _check(name: str, expected: Any, observed: Any, result: bool | None, reason: str) -> ReconciliationCheck:
    status = CheckStatus.UNKNOWN if result is None else CheckStatus.PASS if result else CheckStatus.FAIL
    return ReconciliationCheck(name, status, expected, observed, reason)


def _required(stage: ExecutionStage, threshold: ExecutionStage) -> bool:
    return _STAGE_INDEX[stage] >= _STAGE_INDEX[threshold]


def _action_reconciliation(actions: Sequence[Action], observations: Mapping[str, Any], now: datetime,
                           policy: ReconciliationPolicy) -> tuple[list[ActionFinding], list[ReconciliationCheck]]:
    findings: list[ActionFinding] = []
    checks: list[ReconciliationCheck] = []
    evidence_map = _map(observations.get("actions"))
    for action in actions:
        if action.status not in _IN_FLIGHT:
            findings.append(ActionFinding(action.action_id, action.idempotency_key, action.status.value,
                                          ActionDisposition.NO_ACTION_REQUIRED, None,
                                          "action is not in an in-flight state"))
            continue
        evidence = _map(evidence_map.get(action.action_id))
        outcome = evidence.get("observed_outcome")
        verified = evidence.get("verified") is True
        side_effects = evidence.get("side_effects_applied")
        fresh = False
        try:
            age = (now - _parse_time(evidence.get("observed_at"), f"actions.{action.action_id}.observed_at")).total_seconds()
            fresh = -policy.max_clock_skew_seconds <= age <= policy.max_observation_age_seconds
        except ReconciliationError:
            pass

        if not verified or not fresh or outcome not in {"SUCCEEDED", "FAILED"}:
            disposition = ActionDisposition.INSUFFICIENT_EVIDENCE
            status = CheckStatus.UNKNOWN
            recommendation = None
            reason = "missing or stale verified outcome evidence; do not retry the action"
        elif outcome == "SUCCEEDED":
            disposition = ActionDisposition.CONFIRM_SUCCEEDED
            status = CheckStatus.UNKNOWN
            recommendation = "SUCCEEDED"
            reason = "fresh evidence indicates success, but the action outcome is not yet persisted; record the transition and reconcile again"
        elif side_effects is False:
            disposition = ActionDisposition.CONFIRM_FAILED
            status = CheckStatus.UNKNOWN
            recommendation = "FAILED"
            reason = "fresh evidence confirms failure with no side effects; persist the failed outcome and reconcile again"
        else:
            disposition = ActionDisposition.MANUAL_RECOVERY
            status = CheckStatus.FAIL
            recommendation = "FAILED"
            reason = "failure may have produced side effects; manual recovery is required"
        findings.append(ActionFinding(action.action_id, action.idempotency_key, action.status.value,
                                      disposition, recommendation, reason))
        checks.append(ReconciliationCheck(f"action_outcome:{action.action_id}", status,
                                          "fresh verified terminal outcome",
                                          {"observed_outcome": outcome, "verified": verified,
                                           "fresh": fresh, "side_effects_applied": side_effects}, reason))
    return findings, checks


def reconcile_workflow(workflow: Workflow, observations: Mapping[str, Any], *,
                       actions: Sequence[Action] = (), policy: ReconciliationPolicy | None = None,
                       now: str | datetime | None = None) -> ReconciliationReport:
    """Return a read-only reconciliation report; missing evidence fails closed."""
    if not isinstance(workflow, Workflow):
        raise TypeError("workflow must be a Workflow instance")
    if not isinstance(observations, Mapping):
        raise TypeError("observations must be a mapping")
    selected = policy or ReconciliationPolicy()
    if isinstance(now, datetime):
        if now.tzinfo is None:
            raise ReconciliationError("now must include a timezone")
        checked = now.astimezone(timezone.utc)
    else:
        checked = _parse_time(now, "now") if now is not None else datetime.now(timezone.utc)
    checked_text = checked.isoformat(timespec="microseconds")
    observed_at = observations.get("observed_at")
    checks: list[ReconciliationCheck] = []
    try:
        age = (checked - _parse_time(observed_at, "observed_at")).total_seconds()
        fresh = -selected.max_clock_skew_seconds <= age <= selected.max_observation_age_seconds
        checks.append(_check("observation_freshness", "fresh timezone-aware snapshot", round(age, 3),
                             True if fresh else None,
                             "snapshot is fresh" if fresh else "snapshot is stale or outside allowed clock skew"))
    except ReconciliationError as exc:
        checks.append(_check("observation_freshness", "fresh timezone-aware snapshot", observed_at, None, str(exc)))
    snapshot_fresh = checks[0].status is CheckStatus.PASS

    pg, kafka, consumer = (_map(observations.get(k)) for k in ("postgres", "kafka", "consumer"))
    app, router = _map(observations.get("application")), _map(observations.get("router"))
    stage = workflow.stage
    promoted = _required(stage, ExecutionStage.DB_PROMOTED)
    expected_writer = workflow.target_region if promoted else workflow.source_region
    roles = {str(k): str(v).upper() for k, v in _map(pg.get("roles")).items()}
    primaries = sorted(k for k, v in roles.items() if v == "PRIMARY")
    if not roles:
        writer_result = None
    elif len(primaries) != 1:
        writer_result = False
    elif primaries[0] != expected_writer or pg.get("primary_region") not in (None, expected_writer):
        writer_result = False
    elif not promoted and roles.get(workflow.target_region) not in {"STANDBY", "REPLICA"}:
        writer_result = False
    elif promoted and roles.get(workflow.source_region) == "PRIMARY":
        writer_result = False
    else:
        writer_result = True
    checks.append(_check("postgres_writer_authority", expected_writer,
                          {"roles": roles, "primary_regions": primaries, "reported_primary": pg.get("primary_region")},
                          writer_result, "one primary matches workflow stage" if writer_result else
                          "writer evidence is missing, contradictory, or does not match the workflow stage"))

    for name, threshold, field in (("source_writes_frozen", ExecutionStage.WRITES_FROZEN, "source_writes_frozen"),
                                   ("source_fencing", ExecutionStage.SOURCE_FENCED, "source_fenced")):
        if _required(stage, threshold):
            value = pg.get(field)
            checks.append(_check(name, True, value, value if isinstance(value, bool) else None,
                                 "required local evidence observed" if value is True else f"{field} is not proven"))
        else:
            checks.append(ReconciliationCheck(name, CheckStatus.NOT_APPLICABLE, True, None,
                                              f"not required before {threshold.value}"))

    if _required(stage, ExecutionStage.DATA_PLANE_READY):
        tx = pg.get("active_transactions")
        lag = pg.get("wal_lag_bytes")
        checks.append(_check("postgres_active_transactions", 0, tx,
                             tx == 0 if isinstance(tx, int) else None,
                             "no active transactions" if tx == 0 else "active transaction evidence is missing or non-zero"))
        checks.append(_check("postgres_wal_lag", f"<= {selected.max_wal_lag_bytes}", lag,
                             lag <= selected.max_wal_lag_bytes if isinstance(lag, int) else None,
                             "WAL lag is within policy" if isinstance(lag, int) and lag <= selected.max_wal_lag_bytes
                             else "WAL lag is missing or exceeds policy"))
    else:
        checks.extend([ReconciliationCheck("postgres_active_transactions", CheckStatus.NOT_APPLICABLE, 0, None,
                                            "not required before DATA_PLANE_READY"),
                       ReconciliationCheck("postgres_wal_lag", CheckStatus.NOT_APPLICABLE,
                                            f"<= {selected.max_wal_lag_bytes}", None,
                                            "not required before DATA_PLANE_READY")])

    if _required(stage, ExecutionStage.KAFKA_SWITCHED):
        direction = f"{workflow.target_region}_TO_{workflow.source_region}"
        actual_direction = kafka.get("direction")
        checks.append(_check("kafka_direction", direction, actual_direction,
                             actual_direction == direction if actual_direction is not None else None,
                             "MM2 direction matches target-to-source" if actual_direction == direction
                             else "Kafka direction is missing or inconsistent"))
        brokers = _map(kafka.get("broker_ready"))
        target_ready, source_ready = brokers.get(workflow.target_region), brokers.get(workflow.source_region)
        checks.append(_check("target_kafka_broker", True, target_ready,
                             target_ready if isinstance(target_ready, bool) else None,
                             "target broker is ready" if target_ready is True else "target broker readiness is not proven"))
        mm2 = kafka.get("mm2_running")
        if selected.require_mm2_when_source_available and source_ready is True:
            mm2_result = mm2 if isinstance(mm2, bool) else None
        elif source_ready is False:
            mm2_result = True
        else:
            mm2_result = True if mm2 is True else None
        checks.append(_check("mm2_runtime", "running or old source broker unavailable",
                             {"mm2_running": mm2, "source_broker_ready": source_ready}, mm2_result,
                             "MM2 is consistent with source availability" if mm2_result is True
                             else "MM2/source availability cannot be safely established"))
    else:
        for name, expected in (("kafka_direction", "target-to-source"), ("target_kafka_broker", True),
                               ("mm2_runtime", "policy")):
            checks.append(ReconciliationCheck(name, CheckStatus.NOT_APPLICABLE, expected, None,
                                              "not required before KAFKA_SWITCHED"))

    if _required(stage, ExecutionStage.CONSUMER_VERIFIED):
        checks.append(_check("consumer_verified", True, consumer.get("verified"),
                             consumer.get("verified") if isinstance(consumer.get("verified"), bool) else None,
                             "consumer probe verified" if consumer.get("verified") is True else "consumer verification missing or false"))
        for name, field in (("consumer_database_region", "database_region"), ("consumer_kafka_region", "kafka_region")):
            value = consumer.get(field)
            checks.append(_check(name, workflow.target_region, value,
                                 value == workflow.target_region if value is not None else None,
                                 "consumer points to target region" if value == workflow.target_region else "consumer region does not match target"))
        metrics = consumer.get("probe_metrics")
        checks.append(_check("consumer_probe_metrics", selected.expected_consumer_probe_metrics, metrics,
                             metrics == selected.expected_consumer_probe_metrics if metrics is not None else None,
                             "consumer idempotency probe metrics match" if metrics == selected.expected_consumer_probe_metrics
                             else "consumer probe metrics missing or unexpected"))
        try:
            receipt_age = (checked - _parse_time(consumer.get("verified_at"), "consumer.verified_at")).total_seconds()
            receipt_fresh = -selected.max_clock_skew_seconds <= receipt_age <= selected.max_observation_age_seconds
            receipt_result = True if receipt_fresh else None
            receipt_observed: Any = round(receipt_age, 3)
        except ReconciliationError:
            receipt_result, receipt_observed = None, consumer.get("verified_at")
        checks.append(_check("consumer_receipt_freshness", f"<= {selected.max_observation_age_seconds}s",
                             receipt_observed, receipt_result,
                             "consumer receipt is fresh" if receipt_result else "consumer receipt is stale or missing"))
    else:
        for name, expected in (("consumer_verified", True), ("consumer_database_region", workflow.target_region),
                               ("consumer_kafka_region", workflow.target_region),
                               ("consumer_probe_metrics", selected.expected_consumer_probe_metrics),
                               ("consumer_receipt_freshness", "fresh")):
            checks.append(ReconciliationCheck(name, CheckStatus.NOT_APPLICABLE, expected, None,
                                              "not required before CONSUMER_VERIFIED"))

    if _required(stage, ExecutionStage.DATA_PLANE_READY):
        healthy = _map(app.get("region_healthy")).get(workflow.target_region)
        checks.append(_check("target_application_health", True, healthy,
                             healthy if isinstance(healthy, bool) else None,
                             "target application is healthy" if healthy is True else "target application health is not proven"))
    else:
        checks.append(ReconciliationCheck("target_application_health", CheckStatus.NOT_APPLICABLE, True, None,
                                          "not required before DATA_PLANE_READY"))

    if _required(stage, ExecutionStage.TRAFFIC_COMMITTED):
        marker = f"REGION_{workflow.target_region}"
        route = {"active_region": router.get("active_region"), "response_marker": router.get("response_marker")}
        route_known = all(v is not None for v in route.values())
        route_ok = route["active_region"] == workflow.target_region and route["response_marker"] == marker
        checks.append(_check("http_router_target", {"active_region": workflow.target_region, "response_marker": marker},
                             route, route_ok if route_known else None,
                             "router target and response marker match" if route_ok else "router evidence missing or inconsistent"))
        checks.append(_check("traffic_approval", ApprovalStatus.APPROVED.value, workflow.approval_status.value,
                             workflow.approval_status is ApprovalStatus.APPROVED,
                             "operator approval is recorded" if workflow.approval_status is ApprovalStatus.APPROVED
                             else "traffic commit lacks recorded approval"))
    else:
        for name, expected in (("http_router_target", workflow.target_region), ("traffic_approval", "APPROVED")):
            checks.append(ReconciliationCheck(name, CheckStatus.NOT_APPLICABLE, expected, None,
                                              "not required before TRAFFIC_COMMITTED"))

    findings, action_checks = _action_reconciliation(actions, observations, checked, selected)
    checks.extend(action_checks)
    statuses = {c.status for c in checks}
    overall = CheckStatus.FAIL if CheckStatus.FAIL in statuses else (
        CheckStatus.UNKNOWN if CheckStatus.UNKNOWN in statuses else CheckStatus.PASS)
    return ReconciliationReport(workflow.workflow_id, workflow.version, overall,
                                overall is CheckStatus.PASS and snapshot_fresh,
                                observed_at if isinstance(observed_at, str) else None,
                                checked_text, tuple(checks), tuple(findings))

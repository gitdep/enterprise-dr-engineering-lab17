"""Small, side-effect-free Phase 8.1 demonstration CLI."""

from __future__ import annotations

import argparse
import json

from .models import Action, ActionStatus, ExecutionStage, WorkflowType
from .exercise import run_exercise_suite
from .state_machine import (
    advance_stage,
    create_workflow,
    record_approval,
    request_approval,
    start_assessment,
    mark_prepared,
    transition_action,
)


def run_demo() -> dict[str, object]:
    workflow = create_workflow(
        "phase81-demo-001", WorkflowType.FAILOVER, "A", "B"
    )
    workflow = start_assessment(workflow)
    workflow = mark_prepared(workflow)

    workflow = advance_stage(
        workflow, expected_next_stage=ExecutionStage.WRITES_FROZEN
    )

    # This action is a model-only example. It does not execute a real freeze.
    action = Action(
        action_id="action-freeze-001",
        workflow_id=workflow.workflow_id,
        name="freeze_writes",
        stage=ExecutionStage.WRITES_FROZEN,
        idempotency_key=f"{workflow.workflow_id}:freeze_writes",
    )
    action = transition_action(action, ActionStatus.EXECUTING)
    action = transition_action(action, ActionStatus.SUCCEEDED, result={"simulated": True})

    for stage in (
        ExecutionStage.SOURCE_FENCED,
        ExecutionStage.DB_PROMOTED,
        ExecutionStage.KAFKA_SWITCHED,
        ExecutionStage.CONSUMER_VERIFIED,
        ExecutionStage.DATA_PLANE_READY,
    ):
        workflow = advance_stage(workflow, expected_next_stage=stage)

    workflow = request_approval(workflow)
    workflow = record_approval(
        workflow,
        actor="local-operator",
        approved=True,
        reason="Phase 8.1 state-machine demonstration only",
    )
    workflow = advance_stage(workflow, expected_next_stage=ExecutionStage.TRAFFIC_COMMITTED)
    workflow = advance_stage(workflow, expected_next_stage=ExecutionStage.OBSERVING)
    workflow = advance_stage(workflow, expected_next_stage=ExecutionStage.COMPLETED)
    return {"workflow": workflow.to_dict(), "sample_action": action.to_dict()}


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 8 local DR workflow tools")
    parser.add_argument("command", choices=("demo", "exercise"))
    parser.add_argument("--db", default=None, help="optional SQLite path for the exercise run")
    args = parser.parse_args()
    if args.command == "demo":
        print(json.dumps(run_demo(), indent=2, sort_keys=True))
    elif args.command == "exercise":
        print(json.dumps(run_exercise_suite(args.db), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

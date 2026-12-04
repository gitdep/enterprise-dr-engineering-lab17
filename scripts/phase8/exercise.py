"""Deterministic, local-only DR controller failure exercise harness (Phase 8.7)."""
from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from .models import Action, ExecutionStage, WorkflowType
from .persistence import DurableWorkflowStore
from .recovery import RecoveryManager
from .state_machine import create_workflow, mark_prepared, start_assessment, transition_action
from .models import ActionStatus


@dataclass(frozen=True)
class ExerciseResult:
    scenario: str
    passed: bool
    expected: str
    observed: str
    details: Mapping[str, Any]


class DRExerciseSuite:
    """Exercises controller state/restart behavior; no real infrastructure is changed."""
    def __init__(self, database: str | Path):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)

    def run(self) -> list[ExerciseResult]:
        results: list[ExerciseResult] = []
        store = DurableWorkflowStore(self.database)
        wf = create_workflow("exercise-restart", WorkflowType.FAILOVER, "A", "B")
        wf = start_assessment(wf)
        wf = mark_prepared(wf)
        store.create_workflow(wf)
        action = Action("exercise-action", wf.workflow_id, "freeze_writes", ExecutionStage.WRITES_FROZEN,
                        "exercise-restart:freeze_writes")
        store.create_action(action)
        executing = transition_action(action, ActionStatus.EXECUTING)
        store.save_action(executing, expected_version=action.version, event_type="ACTION_EXECUTING")
        store = DurableWorkflowStore(self.database)  # simulate a new controller process
        def no_evidence(_: str) -> Mapping[str, Any]:
            return {"observed_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
                    "postgres": {}, "kafka": {}, "consumer": {}, "application": {}, "router": {}, "actions": {}}
        recovery = RecoveryManager(store, no_evidence).recover(wf.workflow_id)
        recovered_action = store.load_action(action.action_id)
        passed = recovered_action.status is ActionStatus.OUTCOME_UNKNOWN and not recovery.safe_to_resume
        results.append(ExerciseResult("controller_restart_during_action", passed,
                                      "OUTCOME_UNKNOWN and resume blocked", recovered_action.status.value,
                                      {"safe_to_resume": recovery.safe_to_resume}))
        integrity = store.integrity_check()
        results.append(ExerciseResult("sqlite_integrity_after_restart", bool(integrity.get("ok")),
                                      "integrity_check=ok", str(integrity.get("integrity_check")), integrity))
        return results


def run_exercise_suite(database: str | Path | None = None) -> dict[str, Any]:
    if database is None:
        with tempfile.TemporaryDirectory(prefix="dr-phase87-") as tmp:
            results = DRExerciseSuite(Path(tmp) / "workflow.db").run()
    else:
        results = DRExerciseSuite(database).run()
    return {"suite": "phase8.7-local-controller-recovery", "passed": all(r.passed for r in results),
            "scenarios": [r.__dict__ for r in results],
            "limitations": ["does not stop Docker/Kind or the host", "does not perform PostgreSQL/Kafka/Router operations",
                            "does not prove multi-controller exclusion or power-loss durability"]}

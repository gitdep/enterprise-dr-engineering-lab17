from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from scripts.phase8.exercise import run_exercise_suite
from scripts.phase8.models import WorkflowType
from scripts.phase8.persistence import DurableWorkflowStore
from scripts.phase8.reconciliation import reconcile_workflow, CheckStatus
from scripts.phase8.state_machine import create_workflow, start_assessment, mark_prepared

class ExerciseTests(unittest.TestCase):
    def test_local_restart_exercise_suite_passes(self):
        result = run_exercise_suite()
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["scenarios"]), 2)

    def test_stale_snapshot_fails_closed(self):
        wf = mark_prepared(start_assessment(create_workflow("wf-stale", WorkflowType.FAILOVER, "A", "B")))
        old = "2020-01-01T00:00:00+00:00"
        report = reconcile_workflow(wf, {"observed_at": old}, now=datetime.now(timezone.utc))
        self.assertFalse(report.safe_to_resume)
        self.assertIn("observation_freshness", report.unknowns)

    def test_conflicting_writer_is_a_hard_fail(self):
        wf = mark_prepared(start_assessment(create_workflow("wf-writer", WorkflowType.FAILOVER, "A", "B")))
        now = datetime.now(timezone.utc).isoformat()
        obs = {"observed_at": now, "postgres": {"roles": {"A": "PRIMARY", "B": "PRIMARY"}, "primary_region": "A"}}
        report = reconcile_workflow(wf, obs, now=now)
        self.assertEqual(report.overall_status, CheckStatus.FAIL)
        self.assertIn("postgres_writer_authority", report.drift)

    def test_database_event_journal_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"x.db"; store = DurableWorkflowStore(db)
            wf = create_workflow("wf-journal", WorkflowType.FAILOVER, "A", "B"); store.create_workflow(wf)
            store.append_event(wf.workflow_id, "WORKFLOW", wf.workflow_id, "EXERCISE_MARKER", {"ok": True})
            reopened = DurableWorkflowStore(db)
            self.assertEqual(reopened.list_events(wf.workflow_id)[0]["event_type"], "WORKFLOW_CREATED")
            self.assertEqual(reopened.list_events(wf.workflow_id)[1]["event_type"], "EXERCISE_MARKER")

if __name__ == "__main__": unittest.main()

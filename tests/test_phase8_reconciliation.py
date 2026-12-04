from __future__ import annotations
import json
import unittest
from datetime import datetime, timedelta, timezone
from scripts.phase8.models import Action, ActionStatus, ExecutionStage, WorkflowType
from scripts.phase8.reconciliation import ActionDisposition, CheckStatus, ReconciliationPolicy, reconcile_workflow
from scripts.phase8.state_machine import advance_stage, create_workflow, mark_prepared, record_approval, request_approval, start_assessment

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
STAMP = NOW.isoformat()


def wf_at(stage):
    wf = create_workflow("wf-r", WorkflowType.FAILOVER, "A", "B", now=STAMP)
    if stage == ExecutionStage.IDLE: return wf
    wf = start_assessment(wf, now=STAMP)
    if stage == ExecutionStage.ASSESSING: return wf
    wf = mark_prepared(wf, now=STAMP)
    if stage == ExecutionStage.PREPARED: return wf
    for nxt in (ExecutionStage.WRITES_FROZEN, ExecutionStage.SOURCE_FENCED, ExecutionStage.DB_PROMOTED,
                ExecutionStage.KAFKA_SWITCHED, ExecutionStage.CONSUMER_VERIFIED, ExecutionStage.DATA_PLANE_READY):
        wf = advance_stage(wf, expected_next_stage=nxt, now=STAMP)
        if nxt == stage: return wf
    if stage in (ExecutionStage.TRAFFIC_COMMITTED, ExecutionStage.OBSERVING, ExecutionStage.COMPLETED):
        wf = record_approval(request_approval(wf, now=STAMP), actor="operator", approved=True, reason="test", now=STAMP)
        for nxt in (ExecutionStage.TRAFFIC_COMMITTED, ExecutionStage.OBSERVING, ExecutionStage.COMPLETED):
            wf = advance_stage(wf, expected_next_stage=nxt, now=STAMP)
            if nxt == stage: return wf
    raise AssertionError(stage)


def observations(stage):
    promoted = stage in (ExecutionStage.DB_PROMOTED, ExecutionStage.KAFKA_SWITCHED, ExecutionStage.CONSUMER_VERIFIED,
                         ExecutionStage.DATA_PLANE_READY, ExecutionStage.TRAFFIC_COMMITTED, ExecutionStage.OBSERVING,
                         ExecutionStage.COMPLETED)
    frozen = stage not in (ExecutionStage.IDLE, ExecutionStage.ASSESSING, ExecutionStage.PREPARED)
    fenced = stage not in (ExecutionStage.IDLE, ExecutionStage.ASSESSING, ExecutionStage.PREPARED,
                           ExecutionStage.WRITES_FROZEN)
    ksw = stage in (ExecutionStage.KAFKA_SWITCHED, ExecutionStage.CONSUMER_VERIFIED, ExecutionStage.DATA_PLANE_READY,
                    ExecutionStage.TRAFFIC_COMMITTED, ExecutionStage.OBSERVING, ExecutionStage.COMPLETED)
    cv = stage in (ExecutionStage.CONSUMER_VERIFIED, ExecutionStage.DATA_PLANE_READY, ExecutionStage.TRAFFIC_COMMITTED,
                   ExecutionStage.OBSERVING, ExecutionStage.COMPLETED)
    tc = stage in (ExecutionStage.TRAFFIC_COMMITTED, ExecutionStage.OBSERVING, ExecutionStage.COMPLETED)
    return {"observed_at": STAMP,
            "postgres": {"roles": {"A": "STANDBY", "B": "PRIMARY"} if promoted else {"A": "PRIMARY", "B": "STANDBY"},
                         "primary_region": "B" if promoted else "A", "source_writes_frozen": frozen,
                         "source_fenced": fenced, "active_transactions": 0, "wal_lag_bytes": 0},
            "kafka": {"direction": "B_TO_A" if ksw else "A_TO_B", "broker_ready": {"A": True, "B": True}, "mm2_running": True},
            "consumer": {"verified": cv, "database_region": "B" if cv else None, "kafka_region": "B" if cv else None,
                         "probe_metrics": "1|1" if cv else None, "verified_at": STAMP if cv else None},
            "application": {"region_healthy": {"A": True, "B": True}},
            "router": {"active_region": "B" if tc else "A", "response_marker": "REGION_B" if tc else "REGION_A"},
            "actions": {}}


class Phase83ReconciliationTests(unittest.TestCase):
    def test_prepared_workflow_passes(self):
        wf=wf_at(ExecutionStage.PREPARED); r=reconcile_workflow(wf, observations(wf.stage), now=NOW)
        self.assertEqual(r.overall_status, CheckStatus.PASS); self.assertTrue(r.safe_to_resume)

    def test_completed_workflow_passes(self):
        wf=wf_at(ExecutionStage.COMPLETED); r=reconcile_workflow(wf, observations(wf.stage), now=NOW)
        self.assertEqual(r.overall_status, CheckStatus.PASS)

    def test_missing_snapshot_timestamp_is_unknown(self):
        wf=wf_at(ExecutionStage.PREPARED); obs=observations(wf.stage); obs.pop("observed_at")
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(r.overall_status, CheckStatus.UNKNOWN); self.assertFalse(r.safe_to_resume)

    def test_stale_snapshot_is_unknown(self):
        wf=wf_at(ExecutionStage.PREPARED); obs=observations(wf.stage); obs["observed_at"]=(NOW-timedelta(minutes=8)).isoformat()
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(r.overall_status, CheckStatus.UNKNOWN)

    def test_naive_timestamp_is_unknown(self):
        wf=wf_at(ExecutionStage.PREPARED); obs=observations(wf.stage); obs["observed_at"]="2026-12-04T12:00:00"
        self.assertEqual(reconcile_workflow(wf, obs, now=NOW).overall_status, CheckStatus.UNKNOWN)

    def test_conflicting_writers_fail(self):
        wf=wf_at(ExecutionStage.DB_PROMOTED); obs=observations(wf.stage); obs["postgres"]["roles"]={"A":"PRIMARY","B":"PRIMARY"}
        self.assertIn("postgres_writer_authority", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_wrong_primary_fails(self):
        wf=wf_at(ExecutionStage.DB_PROMOTED); obs=observations(wf.stage); obs["postgres"]["roles"]={"A":"PRIMARY","B":"STANDBY"}; obs["postgres"]["primary_region"]="A"
        self.assertIn("postgres_writer_authority", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_missing_role_data_is_unknown(self):
        wf=wf_at(ExecutionStage.PREPARED); obs=observations(wf.stage); obs["postgres"].pop("roles")
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(next(c.status for c in r.checks if c.name=="postgres_writer_authority"), CheckStatus.UNKNOWN)

    def test_missing_write_freeze_is_unknown(self):
        wf=wf_at(ExecutionStage.WRITES_FROZEN); obs=observations(wf.stage); obs["postgres"].pop("source_writes_frozen")
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(next(c.status for c in r.checks if c.name=="source_writes_frozen"), CheckStatus.UNKNOWN)

    def test_source_not_fenced_fails(self):
        wf=wf_at(ExecutionStage.SOURCE_FENCED); obs=observations(wf.stage); obs["postgres"]["source_fenced"]=False
        self.assertIn("source_fencing", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_kafka_direction_mismatch_fails(self):
        wf=wf_at(ExecutionStage.KAFKA_SWITCHED); obs=observations(wf.stage); obs["kafka"]["direction"]="A_TO_B"
        self.assertIn("kafka_direction", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_mm2_can_be_down_if_old_source_broker_is_unavailable(self):
        wf=wf_at(ExecutionStage.KAFKA_SWITCHED); obs=observations(wf.stage); obs["kafka"]["broker_ready"]["A"]=False; obs["kafka"]["mm2_running"]=False
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(next(c.status for c in r.checks if c.name=="mm2_runtime"), CheckStatus.PASS)

    def test_target_broker_not_ready_fails(self):
        wf=wf_at(ExecutionStage.KAFKA_SWITCHED); obs=observations(wf.stage); obs["kafka"]["broker_ready"]["B"]=False
        self.assertIn("target_kafka_broker", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_consumer_wrong_region_fails(self):
        wf=wf_at(ExecutionStage.CONSUMER_VERIFIED); obs=observations(wf.stage); obs["consumer"]["database_region"]="A"
        self.assertIn("consumer_database_region", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_stale_consumer_receipt_is_unknown(self):
        wf=wf_at(ExecutionStage.CONSUMER_VERIFIED); obs=observations(wf.stage); obs["consumer"]["verified_at"]=(NOW-timedelta(hours=1)).isoformat()
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(next(c.status for c in r.checks if c.name=="consumer_receipt_freshness"), CheckStatus.UNKNOWN)

    def test_wal_lag_over_policy_fails(self):
        wf=wf_at(ExecutionStage.DATA_PLANE_READY); obs=observations(wf.stage); obs["postgres"]["wal_lag_bytes"]=123
        self.assertIn("postgres_wal_lag", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_active_transactions_fail(self):
        wf=wf_at(ExecutionStage.DATA_PLANE_READY); obs=observations(wf.stage); obs["postgres"]["active_transactions"]=1
        self.assertIn("postgres_active_transactions", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_unhealthy_application_fails(self):
        wf=wf_at(ExecutionStage.DATA_PLANE_READY); obs=observations(wf.stage); obs["application"]["region_healthy"]["B"]=False
        self.assertIn("target_application_health", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_router_mismatch_after_commit_fails(self):
        wf=wf_at(ExecutionStage.TRAFFIC_COMMITTED); obs=observations(wf.stage); obs["router"]["active_region"]="A"
        self.assertIn("http_router_target", reconcile_workflow(wf, obs, now=NOW).drift)

    def test_missing_router_evidence_is_unknown(self):
        wf=wf_at(ExecutionStage.TRAFFIC_COMMITTED); obs=observations(wf.stage); obs["router"]={}
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(next(c.status for c in r.checks if c.name=="http_router_target"), CheckStatus.UNKNOWN)

    def test_unknown_action_without_evidence_blocks_resume(self):
        wf=wf_at(ExecutionStage.DB_PROMOTED); a=Action("a1", wf.workflow_id, "promote", ExecutionStage.DB_PROMOTED, "wf:promote", status=ActionStatus.OUTCOME_UNKNOWN)
        r=reconcile_workflow(wf, observations(wf.stage), actions=[a], now=NOW)
        self.assertEqual(r.action_findings[0].disposition, ActionDisposition.INSUFFICIENT_EVIDENCE); self.assertFalse(r.safe_to_resume)

    def test_unknown_action_success_evidence_can_be_confirmed(self):
        wf=wf_at(ExecutionStage.DB_PROMOTED); a=Action("a2", wf.workflow_id, "promote", ExecutionStage.DB_PROMOTED, "wf:promote2", status=ActionStatus.OUTCOME_UNKNOWN)
        obs=observations(wf.stage); obs["actions"]["a2"]={"observed_outcome":"SUCCEEDED","verified":True,"observed_at":STAMP}
        r=reconcile_workflow(wf, obs, actions=[a], now=NOW)
        self.assertEqual(r.action_findings[0].disposition, ActionDisposition.CONFIRM_SUCCEEDED)
        self.assertEqual(r.overall_status, CheckStatus.UNKNOWN)
        self.assertFalse(r.safe_to_resume)

    def test_failed_action_only_confirmed_when_no_side_effects(self):
        wf=wf_at(ExecutionStage.DB_PROMOTED); a=Action("a3", wf.workflow_id, "promote", ExecutionStage.DB_PROMOTED, "wf:promote3", status=ActionStatus.OUTCOME_UNKNOWN)
        obs=observations(wf.stage); obs["actions"]["a3"]={"observed_outcome":"FAILED","verified":True,"observed_at":STAMP,"side_effects_applied":False}
        r=reconcile_workflow(wf, obs, actions=[a], now=NOW)
        self.assertEqual(r.action_findings[0].disposition, ActionDisposition.CONFIRM_FAILED)
        self.assertEqual(r.overall_status, CheckStatus.UNKNOWN)
        self.assertFalse(r.safe_to_resume)

    def test_failed_action_with_possible_side_effects_requires_manual_recovery(self):
        wf=wf_at(ExecutionStage.DB_PROMOTED); a=Action("a4", wf.workflow_id, "promote", ExecutionStage.DB_PROMOTED, "wf:promote4", status=ActionStatus.OUTCOME_UNKNOWN)
        obs=observations(wf.stage); obs["actions"]["a4"]={"observed_outcome":"FAILED","verified":True,"observed_at":STAMP,"side_effects_applied":True}
        r=reconcile_workflow(wf, obs, actions=[a], now=NOW); self.assertEqual(r.action_findings[0].disposition, ActionDisposition.MANUAL_RECOVERY)

    def test_engine_does_not_mutate_workflow(self):
        wf=wf_at(ExecutionStage.PREPARED); before=wf.to_dict(); reconcile_workflow(wf, observations(wf.stage), now=NOW)
        self.assertEqual(wf.to_dict(), before)

    def test_report_is_json_friendly(self):
        wf=wf_at(ExecutionStage.PREPARED); report=reconcile_workflow(wf, observations(wf.stage), now=NOW)
        self.assertIn('"overall_status": "PASS"', json.dumps(report.to_dict()))

    def test_policy_rejects_invalid_limits(self):
        with self.assertRaises(ValueError): ReconciliationPolicy(max_observation_age_seconds=0)
        with self.assertRaises(ValueError): ReconciliationPolicy(max_wal_lag_bytes=-1)

    def test_future_snapshot_beyond_skew_is_unknown(self):
        wf=wf_at(ExecutionStage.PREPARED); obs=observations(wf.stage); obs["observed_at"]=(NOW+timedelta(minutes=3)).isoformat()
        r=reconcile_workflow(wf, obs, now=NOW); self.assertEqual(r.overall_status, CheckStatus.UNKNOWN)


if __name__ == "__main__":
    unittest.main()

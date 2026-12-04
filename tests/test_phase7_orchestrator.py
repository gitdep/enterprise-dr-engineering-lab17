from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "phase7" / "orchestrator.py"
spec = importlib.util.spec_from_file_location("phase7_orchestrator", MODULE_PATH)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class Phase7OrchestratorParsingTests(unittest.TestCase):
    def test_mm2_parser_requires_exactly_one_enabled_direction(self):
        a_to_b = "A->B.enabled = true\nB->A.enabled = false\n"
        b_to_a = "A->B.enabled = false\nB->A.enabled = true\n"
        split_brain = "A->B.enabled = true\nB->A.enabled = true\n"
        disabled = "A->B.enabled = false\nB->A.enabled = false\n"
        self.assertEqual(module.parse_mm2_direction(a_to_b), "A_TO_B")
        self.assertEqual(module.parse_mm2_direction(b_to_a), "B_TO_A")
        self.assertIsNone(module.parse_mm2_direction(split_brain))
        self.assertIsNone(module.parse_mm2_direction(disabled))

    def test_partition_offsets_parse_topic_partition_high_watermarks(self):
        text = "dr.events.payments:0:10\ndr.events.payments:1:22\n"
        self.assertEqual(module.parse_partition_offsets(text), {0: 10, 1: 22})

    def test_group_offset_parser_extracts_one_topic(self):
        text = (
            "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID\n"
            "dr-p7x-integrated-ledger A.dr.events.payments 0 9 10 1 - - -\n"
            "dr-p7x-integrated-ledger A.dr.events.payments 1 19 20 1 - - -\n"
            "dr-p7x-integrated-ledger B.dr.events.payments 0 1 1 0 - - -\n"
        )
        self.assertEqual(
            module.parse_group_offsets(text, "A.dr.events.payments"),
            {0: 9, 1: 19},
        )

    def test_group_offset_parser_handles_leading_diagnostic_lines(self):
        text = (
            "Consumer group state: Stable\n"
            "GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID\n"
            "dr-p7x-integrated-ledger A.dr.events.payments 2 31 32 1 - - -\n"
        )
        self.assertEqual(module.parse_group_offsets(text, "A.dr.events.payments"), {2: 31})

    def test_kafka_consumer_group_regex_in_default_mm2_config(self):
        config = (ROOT / "deploy" / "kafka" / "config" / "mm2.properties").read_text()
        self.assertIn("dr-p7x-integrated-ledger", config)
        self.assertIn("A->B.enabled = true", config)
        self.assertIn("B->A.enabled = false", config)

    def test_integrated_consumer_runner_requires_primary_and_receipt(self):
        source = (ROOT / "scripts" / "phase7" / "consume-integrated.sh").read_text()
        self.assertIn("SELECT pg_is_in_recovery()", source)
        self.assertIn('[[ "$metrics" == "1|1" ]]', source)
        self.assertIn("consumer-smoke", source)
        self.assertIn("kafka-tools-pg", source)
        self.assertIn("--no-deps", source)

    def test_integrated_consumer_uses_bash_3_2_portable_region_mapping(self):
        source = (ROOT / "scripts" / "phase7" / "consume-integrated.sh").read_text()
        self.assertNotIn("${region_db,,}", source)
        self.assertNotIn("${region_kafka,,}", source)
        self.assertIn('A) pg_service="pg-a"', source)
        self.assertIn('B) pg_service="pg-b"', source)
        self.assertIn('A) kafka_service="kafka-a"', source)
        self.assertIn('B) kafka_service="kafka-b"', source)
        self.assertIn('topic_list="${probe_topic}"', source)
        self.assertIn('for base_topic in dr.events.payments; do', source)
        self.assertNotIn('dr.events.replication-probe', source)

    def test_replication_gate_does_not_require_group_offsets_for_telemetry_topic(self):
        adapter = module.KafkaAdapter.__new__(module.KafkaAdapter)
        adapter.config = {
            "consumer_group": "dr-p7x-integrated-ledger",
            "replicated_topics": ["dr.events.payments", "dr.events.replication-probe"],
            "group_offset_topics": ["dr.events.payments"],
        }
        all_topics = {
            "A": {"dr.events.payments", "dr.events.replication-probe"},
            "B": {"A.dr.events.payments", "A.dr.events.replication-probe"},
        }
        adapter._topics = lambda region: all_topics[region]
        end_offsets = {
            ("A", "dr.events.payments"): {0: 5, 1: 2},
            ("B", "A.dr.events.payments"): {0: 5, 1: 2},
            ("A", "dr.events.replication-probe"): {0: 0},
            ("B", "A.dr.events.replication-probe"): {0: 0},
        }
        start_offsets = {key: {partition: 0 for partition in value} for key, value in end_offsets.items()}
        adapter._offsets = lambda region, topic, timestamp=-1: (
            end_offsets[(region, topic)] if timestamp == -1 else start_offsets[(region, topic)]
        )
        adapter._group_offsets = lambda region, topic, group: (
            {0: 4, 1: 1} if region == "A" and topic == "dr.events.payments"
            else {0: 4, 1: 1} if region == "B" and topic == "A.dr.events.payments"
            else {}
        )
        result = adapter.replication_gate("A", "B")
        self.assertTrue(result["topic_caught_up"])
        self.assertTrue(result["group_offsets_translated"])
        self.assertTrue(result["topics"]["dr.events.replication-probe"]["group_offsets_not_required"])

    def test_replication_gate_fails_if_target_high_watermark_is_ahead(self):
        adapter = module.KafkaAdapter.__new__(module.KafkaAdapter)
        adapter.config = {
            "consumer_group": "dr-p7x-integrated-ledger",
            "replicated_topics": ["dr.events.payments"],
            "group_offset_topics": ["dr.events.payments"],
        }
        adapter._topics = lambda region: (
            {"dr.events.payments"} if region == "A" else {"A.dr.events.payments"}
        )
        adapter._offsets = lambda region, topic, timestamp=-1: (
            ({0: 5} if region == "A" else {0: 6}) if timestamp == -1 else {0: 0}
        )
        adapter._group_offsets = lambda region, topic, group: {0: 4}
        result = adapter.replication_gate("A", "B")
        self.assertFalse(result["topic_caught_up"])
        self.assertFalse(result["topics"]["dr.events.payments"]["caught_up"])

    def test_target_region_can_serve_when_old_source_broker_is_unavailable(self):
        snapshot = module.KafkaSnapshot(
            broker_ready={"A": False, "B": True},
            mm2_running=False,
            direction="B_TO_A",
        )
        checks = module.post_promotion_kafka_checks(snapshot, "A", "B")
        self.assertTrue(checks["target_kafka_broker_ready"])
        self.assertTrue(checks["mm2_running_or_old_source_unavailable"])
        self.assertTrue(checks["mm2_direction_is_reversed_for_new_active_region"])

    def test_old_source_reachable_requires_mm2_running(self):
        snapshot = module.KafkaSnapshot(
            broker_ready={"A": True, "B": True},
            mm2_running=False,
            direction="B_TO_A",
        )
        checks = module.post_promotion_kafka_checks(snapshot, "A", "B")
        self.assertFalse(checks["mm2_running_or_old_source_unavailable"])


    def test_replication_gate_rejects_stale_in_range_group_offset(self):
        adapter = module.KafkaAdapter.__new__(module.KafkaAdapter)
        adapter.config = {
            "consumer_group": "dr-p7x-integrated-ledger",
            "replicated_topics": ["dr.events.payments"],
            "group_offset_topics": ["dr.events.payments"],
        }
        adapter._topics = lambda region: (
            {"dr.events.payments"} if region == "A" else {"A.dr.events.payments"}
        )
        adapter._offsets = lambda region, topic, timestamp=-1: (
            {0: 10} if timestamp == -1 else {0: 0}
        )
        adapter._group_offsets = lambda region, topic, group: (
            {0: 9} if region == "A" else {0: 2}
        )
        result = adapter.replication_gate("A", "B")
        self.assertTrue(result["topic_caught_up"])
        self.assertFalse(result["group_offsets_translated"])
        self.assertEqual(result["topics"]["dr.events.payments"]["source_consumer_lag_records"], {0: 1})
        self.assertEqual(result["topics"]["dr.events.payments"]["target_consumer_lag_records"], {0: 8})

    def test_mm2_direction_attestation_requires_recent_matching_operator_ack(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            record = {
                "event_id": "evt-1",
                "timestamp": now.isoformat(),
                "event": "mm2_direction_attested",
                "direction": "B_TO_A",
                "source_frozen_attested": True,
                "old_consumer_stopped_attested": True,
            }
            path.write_text(json.dumps(record) + "\n")
            valid, _ = module.validate_mm2_direction_attestation(path, "B_TO_A", now=now)
            self.assertTrue(valid)
            invalid_direction, _ = module.validate_mm2_direction_attestation(path, "A_TO_B", now=now)
            self.assertFalse(invalid_direction)
            record["old_consumer_stopped_attested"] = False
            path.write_text(json.dumps(record) + "\n")
            invalid_ack, _ = module.validate_mm2_direction_attestation(path, "B_TO_A", now=now)
            self.assertFalse(invalid_ack)
            record["old_consumer_stopped_attested"] = True
            record["timestamp"] = "2020-01-01T00:00:00+00:00"
            path.write_text(json.dumps(record) + "\n")
            stale, _ = module.validate_mm2_direction_attestation(path, "B_TO_A", now=now)
            self.assertFalse(stale)


    def test_cross_layer_commit_blocks_without_attestation_then_allows_verified_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            events = root / "events.jsonl"
            receipt_dir = root / "consumer-smoke"
            receipt_dir.mkdir()
            now = datetime.now(timezone.utc).isoformat()
            (receipt_dir / "region-B.json").write_text(json.dumps({
                "verified": True,
                "database_region": "B",
                "kafka_region": "B",
                "run_id": "test-run",
                "consumer_group": "dr-p7x-integrated-ledger",
                "probe_idempotency_key": "test-run-probe-0",
                "delivered_messages": 1,
                "probe_metrics": "1|1",
                "verified_at": now,
            }))
            route_calls = []
            store = SimpleNamespace(
                events_path=events,
                event=lambda *args, **kwargs: None,
            )
            orchestrator = module.CrossLayerOrchestrator.__new__(module.CrossLayerOrchestrator)
            orchestrator.dr = SimpleNamespace(
                router=SimpleNamespace(current_target=lambda: "A"),
                store=store,
                inspector=SimpleNamespace(inspect=lambda region: SimpleNamespace(healthy=True, reasons=[])),
                cutover=lambda target, approved, reason: route_calls.append((target, approved)) or {
                    "changed": True, "from": "A", "to": target, "response_marker": "REGION_B"
                },
            )
            orchestrator.pg = SimpleNamespace(inspect=lambda: module.PostgresSnapshot(
                primary="B", active_transactions=0, reasons=[]
            ))
            orchestrator.kafka = SimpleNamespace(inspect=lambda: module.KafkaSnapshot(
                broker_ready={"A": True, "B": True}, mm2_running=True, direction="B_TO_A"
            ))
            orchestrator.data_plane = {
                "consumer_receipt_max_age_seconds": 3600,
                "operator_attestation_max_age_seconds": 3600,
                "kafka": {"consumer_group": "dr-p7x-integrated-ledger"},
            }
            orchestrator.receipt_dir = receipt_dir

            with self.assertRaises(module.OrchestrationError) as caught:
                orchestrator.commit("B", approved=True)
            self.assertIn("source_producer_freeze_and_old_consumer_stop_attested", str(caught.exception))
            self.assertEqual(route_calls, [])

            events.write_text(json.dumps({
                "event_id": "attestation-1",
                "timestamp": now,
                "event": "mm2_direction_attested",
                "direction": "B_TO_A",
                "source_frozen_attested": True,
                "old_consumer_stopped_attested": True,
            }) + "\n")
            result = orchestrator.commit("B", approved=True)
            self.assertTrue(result["changed"])
            self.assertEqual(route_calls, [("B", True)])

    def test_phase7_tools_service_uses_optional_external_postgres_network(self):
        compose = (ROOT / "deploy" / "kafka" / "compose.yaml").read_text()
        self.assertIn("kafka-tools-pg:", compose)
        self.assertIn('profiles: ["phase7-integrated"]', compose)
        self.assertIn("name: enterprise-dr-pg-lab-net", compose)

    def test_policy_separates_replicated_topics_from_consumer_offset_topics(self):
        import json
        policy = json.loads((ROOT / "config" / "phase7-policy.json").read_text())
        kafka = policy["integration"]["kafka"]
        self.assertEqual(
            set(kafka["replicated_topics"]),
            {"dr.events.payments", "dr.events.replication-probe"},
        )
        self.assertEqual(kafka["group_offset_topics"], ["dr.events.payments"])

    def test_database_sink_schema_is_append_only_and_granted_to_app_role(self):
        schema = (ROOT / "deploy" / "postgres" / "sql" / "kafka-consumer-schema.sql").read_text()
        self.assertIn("CREATE SCHEMA IF NOT EXISTS dr_kafka", schema)
        self.assertIn("idempotency_key TEXT NOT NULL UNIQUE", schema)
        self.assertIn("GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA dr_kafka TO dr_app", schema)
        self.assertIn("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA dr_kafka TO dr_app", schema)
        self.assertNotIn("GRANT UPDATE", schema)
        self.assertNotIn("GRANT DELETE", schema)

    def test_mm2_direction_switch_requires_operator_attestations_and_no_deps(self):
        source = (ROOT / "scripts" / "phase7" / "set-kafka-direction.sh").read_text()
        self.assertIn('P7X_CONFIRM_SOURCE_FROZEN:-NO', source)
        self.assertIn('P7X_CONFIRM_CONSUMER_STOPPED:-NO', source)
        self.assertIn('--no-deps --force-recreate mm2', source)
        self.assertIn('restored the prior config', source)
        self.assertIn(r'dr\\.events\\.(payments|replication-probe)', source)
        self.assertIn('mm2_direction_attested', source)
        self.assertIn('source_frozen_attested', source)

    def test_phase7x_make_targets_wire_approval_and_freeze_controls(self):
        makefile = (ROOT / "Makefile").read_text()
        for target in ("p7x-status", "p7x-plan", "p7x-db-init", "p7x-kafka-direction", "p7x-consume", "p7x-commit"):
            self.assertIn(target + ":", makefile)
        self.assertIn("P7X_CONFIRM_SOURCE_FROZEN", makefile)
        self.assertIn("P7X_CONFIRM_CONSUMER_STOPPED", makefile)
        self.assertIn("--approve", makefile)


if __name__ == "__main__":
    unittest.main()

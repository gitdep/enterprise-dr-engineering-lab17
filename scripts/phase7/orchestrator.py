#!/usr/bin/env python3
"""Cross-layer Phase 7 orchestrator: PostgreSQL + Kafka + HTTP Router.

PostgreSQL promotion and application producer/consumer freezes remain explicit
operator actions. This coordinator verifies those data-plane states and only
allows the HTTP Router to move after the target DB, Kafka and HTTP gates pass.
Never point this Local Lite lab at production systems.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
sys.path.insert(0, str(SCRIPT_DIR))
from controller import ControllerError, DRController, REGIONS, other_region  # noqa: E402


class OrchestrationError(RuntimeError):
    """Expected operational or gate failure."""


def parse_mm2_direction(text: str) -> str | None:
    """Return A_TO_B/B_TO_A only when exactly one direction is enabled."""
    values: dict[str, bool] = {}
    for flow in ("A->B", "B->A"):
        matches = re.findall(
            r"(?m)^\s*" + re.escape(flow + ".enabled") + r"\s*=\s*(true|false)\s*$",
            text,
            re.IGNORECASE,
        )
        if len(matches) != 1:
            return None
        values[flow] = matches[0].lower() == "true"
    if values["A->B"] == values["B->A"]:
        return None
    return "A_TO_B" if values["A->B"] else "B_TO_A"


def parse_partition_offsets(text: str) -> dict[int, int]:
    """Parse kafka-get-offsets output (topic:partition:offset)."""
    result: dict[int, int] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.rsplit(":", 2)
        if len(parts) != 3:
            continue
        try:
            partition, offset = int(parts[1]), int(parts[2])
        except ValueError:
            continue
        result[partition] = offset
    return result


def parse_group_offsets(text: str, topic: str) -> dict[int, int]:
    """Extract committed offsets for one topic from kafka-consumer-groups output."""
    lines = [line.split() for line in text.splitlines() if line.strip()]
    header: list[str] | None = None
    header_index: int | None = None
    for index, columns in enumerate(lines):
        normalized = [item.upper() for item in columns]
        if "TOPIC" in normalized and "PARTITION" in normalized and "CURRENT-OFFSET" in normalized:
            header = normalized
            header_index = index
            break
    if header is None or header_index is None:
        return {}
    topic_index = header.index("TOPIC")
    partition_index = header.index("PARTITION")
    offset_index = header.index("CURRENT-OFFSET")
    result: dict[int, int] = {}
    for columns in lines[header_index + 1:]:
        if len(columns) <= max(topic_index, partition_index, offset_index):
            continue
        if columns[topic_index] != topic:
            continue
        try:
            result[int(columns[partition_index])] = int(columns[offset_index])
        except ValueError:
            continue
    return result


@dataclass
class PostgresSnapshot:
    running_services: list[str] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)
    primary: str | None = None
    standby: str | None = None
    wal_lag_bytes: int | None = None
    active_transactions: int | None = None
    reasons: list[str] = field(default_factory=list)

    @property
    def available(self) -> bool:
        return bool(self.primary)


@dataclass
class KafkaSnapshot:
    running_services: list[str] = field(default_factory=list)
    broker_ready: dict[str, bool] = field(default_factory=lambda: {"A": False, "B": False})
    mm2_running: bool = False
    direction: str | None = None
    reasons: list[str] = field(default_factory=list)

    @property
    def brokers_ready(self) -> bool:
        return all(self.broker_ready.values())


class CommandRunner:
    def run(self, argv: Sequence[str], timeout: int = 30) -> str:
        try:
            result = subprocess.run(
                list(argv), cwd=ROOT, text=True, capture_output=True, timeout=timeout, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise OrchestrationError(f"command could not run: {argv[0]}: {exc}") from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise OrchestrationError(
                f"command exited {result.returncode}: {' '.join(argv[:5])}; {detail[-800:]}"
            )
        return result.stdout.strip()


class PostgresAdapter:
    def __init__(self, config: dict[str, Any], runner: CommandRunner | None = None):
        self.config = config
        self.runner = runner or CommandRunner()
        self.compose_file = ROOT / config["compose_file"]
        self.env_file = self.compose_file.parent / ".env"
        self.user = self._env_value("POSTGRES_USER", "dr_admin")
        self.database = self._env_value("POSTGRES_DB", "dr_lab")

    def _env_value(self, key: str, default: str) -> str:
        if not self.env_file.exists():
            return default
        for line in self.env_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith(key + "="):
                value = stripped.split("=", 1)[1].strip()
                return value.strip('"').strip("'")
        return default

    def _compose(self, *args: str, timeout: int = 30) -> str:
        command = ["docker", "compose"]
        if self.env_file.exists():
            command += ["--env-file", str(self.env_file)]
        command += ["-f", str(self.compose_file), *args]
        return self.runner.run(command, timeout=timeout)

    def _psql(self, service: str, query: str) -> str:
        return self._compose(
            "exec", "-T", service, "psql", "-X", "-v", "ON_ERROR_STOP=1",
            "-U", self.user, "-d", self.database, "-Atqc", query, timeout=20
        ).strip()

    def inspect(self) -> PostgresSnapshot:
        snapshot = PostgresSnapshot()
        try:
            output = self._compose("ps", "--status", "running", "--services")
        except OrchestrationError as exc:
            snapshot.reasons.append(f"PostgreSQL Compose unavailable: {exc}")
            return snapshot
        snapshot.running_services = sorted(set(output.split()))
        for region in REGIONS:
            service = f"pg-{region.lower()}"
            if service not in snapshot.running_services:
                snapshot.reasons.append(f"PostgreSQL service {service} is not running")
                continue
            try:
                role = self._psql(service, "SELECT CASE WHEN pg_is_in_recovery() THEN 'standby' ELSE 'primary' END")
                if role not in {"primary", "standby"}:
                    raise OrchestrationError(f"unexpected role response {role!r}")
                snapshot.roles[region] = role
            except OrchestrationError as exc:
                snapshot.reasons.append(f"Cannot inspect {service}: {exc}")

        primaries = [region for region, role in snapshot.roles.items() if role == "primary"]
        standbys = [region for region, role in snapshot.roles.items() if role == "standby"]
        if len(primaries) == 1:
            snapshot.primary = primaries[0]
        elif len(primaries) == 0:
            snapshot.reasons.append("No writable PostgreSQL primary detected")
        else:
            snapshot.reasons.append(f"Multiple PostgreSQL primaries detected: {primaries}")
        if len(standbys) == 1:
            snapshot.standby = standbys[0]
        elif len(standbys) > 1:
            snapshot.reasons.append(f"Unexpected multiple PostgreSQL standbys: {standbys}")

        if snapshot.primary:
            service = f"pg-{snapshot.primary.lower()}"
            metrics_sql = (
                "SELECT COALESCE((SELECT MAX(GREATEST(0, CEIL(pg_wal_lsn_diff(" 
                "pg_current_wal_flush_lsn(), replay_lsn))::bigint)) FROM pg_stat_replication "
                "WHERE state = 'streaming'), -1)::text || '|' || "
                "(SELECT COUNT(*)::text FROM pg_stat_activity WHERE datname=current_database() "
                "AND pid <> pg_backend_pid() AND xact_start IS NOT NULL)"
            )
            try:
                raw = self._psql(service, metrics_sql)
                lag_text, tx_text = raw.split("|", 1)
                snapshot.wal_lag_bytes = None if int(lag_text) < 0 else int(lag_text)
                snapshot.active_transactions = int(tx_text)
                if snapshot.standby and snapshot.wal_lag_bytes is None:
                    snapshot.reasons.append("Primary has no streaming replication row for its standby")
            except (OrchestrationError, ValueError) as exc:
                snapshot.reasons.append(f"Cannot inspect primary WAL/transaction state: {exc}")
        return snapshot


class KafkaAdapter:
    def __init__(self, config: dict[str, Any], runner: CommandRunner | None = None):
        self.config = config
        self.runner = runner or CommandRunner()
        self.compose_file = ROOT / config["compose_file"]
        self.env_file = self.compose_file.parent / ".env"
        self.mm2_file = ROOT / config["mm2_config"]
        self.project = config["project_name"]

    def _compose(self, *args: str, timeout: int = 30) -> str:
        command = ["docker", "compose", "--project-name", self.project]
        if self.env_file.exists():
            command += ["--env-file", str(self.env_file)]
        command += ["-f", str(self.compose_file), *args]
        return self.runner.run(command, timeout=timeout)

    def inspect(self) -> KafkaSnapshot:
        snapshot = KafkaSnapshot()
        try:
            output = self._compose("ps", "--status", "running", "--services")
            snapshot.running_services = sorted(set(output.split()))
        except OrchestrationError as exc:
            snapshot.reasons.append(f"Kafka Compose unavailable: {exc}")
            return snapshot

        for region in REGIONS:
            service = f"kafka-{region.lower()}"
            if service not in snapshot.running_services:
                snapshot.reasons.append(f"Kafka broker service {service} is not running")
                continue
            try:
                self._compose(
                    "exec", "-T", service, "/opt/kafka/bin/kafka-broker-api-versions.sh",
                    "--bootstrap-server", f"kafka-{region.lower()}:9092", timeout=20
                )
                snapshot.broker_ready[region] = True
            except OrchestrationError as exc:
                snapshot.reasons.append(f"Kafka broker {region} API probe failed: {exc}")

        snapshot.mm2_running = "mm2" in snapshot.running_services
        if not snapshot.mm2_running:
            snapshot.reasons.append("MirrorMaker 2 service is not running")
        try:
            snapshot.direction = parse_mm2_direction(self.mm2_file.read_text(encoding="utf-8"))
        except OSError as exc:
            snapshot.reasons.append(f"Cannot read MM2 config: {exc}")
        if snapshot.direction is None:
            snapshot.reasons.append("MM2 config does not enable exactly one replication direction")
        return snapshot

    def _topics(self, region: str) -> set[str]:
        service = f"kafka-{region.lower()}"
        output = self._compose(
            "exec", "-T", service, "/opt/kafka/bin/kafka-topics.sh",
            "--bootstrap-server", f"kafka-{region.lower()}:9092", "--list", timeout=20
        )
        return {line.strip() for line in output.splitlines() if line.strip()}

    def _offsets(self, region: str, topic: str, timestamp: int = -1) -> dict[int, int]:
        service = f"kafka-{region.lower()}"
        output = self._compose(
            "exec", "-T", service, "/opt/kafka/bin/kafka-get-offsets.sh",
            "--bootstrap-server", f"kafka-{region.lower()}:9092", "--topic", topic,
            "--time", str(timestamp), timeout=20
        )
        return parse_partition_offsets(output)

    def _group_offsets(self, region: str, topic: str, group_id: str) -> dict[int, int]:
        service = f"kafka-{region.lower()}"
        output = self._compose(
            "exec", "-T", service, "/opt/kafka/bin/kafka-consumer-groups.sh",
            "--bootstrap-server", f"kafka-{region.lower()}:9092", "--describe",
            "--group", group_id, timeout=20
        )
        return parse_group_offsets(output, topic)

    def replication_gate(self, source: str, target: str) -> dict[str, Any]:
        group_id = self.config["consumer_group"]
        business_topics = list(self.config["replicated_topics"])
        group_offset_topics = set(self.config.get("group_offset_topics", ["dr.events.payments"]))
        result: dict[str, Any] = {
            "expected_direction": f"{source}_TO_{target}",
            "consumer_group": group_id,
            "topics": {},
            "topic_caught_up": False,
            "group_offsets_translated": False,
            "reasons": [],
        }
        topic_checks: list[bool] = []
        group_checks: list[bool] = []
        for topic in business_topics:
            remote_topic = f"{source}.{topic}"
            topic_result: dict[str, Any] = {
                "remote_topic": remote_topic,
                "source_offsets": {},
                "target_offsets": {},
                "mirror_lag_records": None,
                "source_group_offsets": {},
                "target_group_offsets": {},
                "caught_up": False,
                "group_offsets_translated": False,
                "reasons": [],
            }
            try:
                source_topics = self._topics(source)
                target_topics = self._topics(target)
                if topic not in source_topics:
                    raise OrchestrationError(f"source topic {topic} is missing in Region {source}")
                if remote_topic not in target_topics:
                    raise OrchestrationError(f"mirrored topic {remote_topic} is missing in Region {target}")
                source_offsets = self._offsets(source, topic, -1)
                target_offsets = self._offsets(target, remote_topic, -1)
                source_start = self._offsets(source, topic, -2)
                target_start = self._offsets(target, remote_topic, -2)
                topic_result["source_offsets"] = source_offsets
                topic_result["target_offsets"] = target_offsets
                topic_result["source_start_offsets"] = source_start
                topic_result["target_start_offsets"] = target_start
                partition_sets_match = (
                    bool(source_offsets)
                    and source_offsets.keys() == target_offsets.keys() == source_start.keys() == target_start.keys()
                )
                if not partition_sets_match:
                    raise OrchestrationError("source/remote topic partition sets are empty or different")
                # Compare retained log lengths, not absolute offsets: source and
                # remote topics can have different base offsets after retention.
                source_lengths = {p: source_offsets[p] - source_start[p] for p in source_offsets}
                target_lengths = {p: target_offsets[p] - target_start[p] for p in target_offsets}
                lag = sum(abs(source_lengths[p] - target_lengths[p]) for p in source_lengths)
                topic_result["mirror_lag_records"] = lag
                topic_result["caught_up"] = lag == 0
                if lag:
                    topic_result["reasons"].append(
                        f"source/remote retained log lengths differ by {lag} record(s) in total"
                    )
                if topic in group_offset_topics:
                    source_group = self._group_offsets(source, topic, group_id)
                    target_group = self._group_offsets(target, remote_topic, group_id)
                    topic_result["source_group_offsets"] = source_group
                    topic_result["target_group_offsets"] = target_group
                    source_offsets_cover_group = bool(source_group) and all(
                        partition in source_offsets
                        and partition in source_start
                        and source_start[partition] <= committed <= source_offsets[partition]
                        for partition, committed in source_group.items()
                    )
                    target_offsets_cover_group = bool(target_group) and all(
                        partition in target_offsets
                        and partition in target_start
                        and target_start[partition] <= committed <= target_offsets[partition]
                        for partition, committed in target_group.items()
                    )
                    same_partitions = bool(source_group) and source_group.keys() == target_group.keys()
                    # With mirrored retained-log lengths already equal, the number
                    # of records remaining after the translated group offset must
                    # also match. Merely having an in-range target offset is not
                    # sufficient: offset 0 could be stale while still in range.
                    source_consumer_lag = {
                        partition: source_offsets[partition] - committed
                        for partition, committed in source_group.items()
                        if partition in source_offsets
                    }
                    target_consumer_lag = {
                        partition: target_offsets[partition] - committed
                        for partition, committed in target_group.items()
                        if partition in target_offsets
                    }
                    topic_result["source_consumer_lag_records"] = source_consumer_lag
                    topic_result["target_consumer_lag_records"] = target_consumer_lag
                    topic_result["group_offsets_translated"] = (
                        same_partitions
                        and source_offsets_cover_group
                        and target_offsets_cover_group
                        and source_consumer_lag == target_consumer_lag
                    )
                    if not topic_result["group_offsets_translated"]:
                        topic_result["reasons"].append(
                            "consumer group offsets are missing, outside retained topic bounds, "
                            "or translated consumer lag differs between source and target"
                        )
                else:
                    # Telemetry/probe topics can be replicated without the business
                    # consumer ever committing offsets for them.
                    topic_result["group_offsets_translated"] = True
                    topic_result["group_offsets_not_required"] = True
            except OrchestrationError as exc:
                topic_result["reasons"].append(str(exc))
            result["topics"][topic] = topic_result
            topic_checks.append(bool(topic_result["caught_up"]))
            group_checks.append(bool(topic_result["group_offsets_translated"]))
            result["reasons"].extend(f"{topic}: {reason}" for reason in topic_result["reasons"])
        result["topic_caught_up"] = bool(topic_checks) and all(topic_checks)
        result["group_offsets_translated"] = bool(group_checks) and all(group_checks)
        return result



def validate_mm2_direction_attestation(
    events_path: Path,
    expected_direction: str,
    *,
    max_age_seconds: int = 3600,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Require a recent operator attestation for the exact active MM2 direction.

    The event records explicit operator acknowledgement; it is not an automated
    proof that application producers or consumers were actually stopped.
    """
    if not events_path.exists():
        return False, "No MM2 direction attestation audit exists."
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    try:
        lines = events_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return False, f"Cannot read MM2 attestation audit: {exc}"
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event") not in {"mm2_direction_changed", "mm2_direction_attested"}:
            continue
        if event.get("direction") != expected_direction:
            return False, (
                f"Latest MM2 direction attestation is {event.get('direction')!r}; "
                f"expected {expected_direction}."
            )
        if event.get("source_frozen_attested") is not True or event.get("old_consumer_stopped_attested") is not True:
            return False, "MM2 direction event lacks producer-freeze or old-consumer-stop attestation."
        try:
            timestamp = datetime.fromisoformat(str(event["timestamp"]).replace("Z", "+00:00"))
            age = (now_utc - timestamp.astimezone(timezone.utc)).total_seconds()
        except (KeyError, TypeError, ValueError):
            return False, "MM2 direction attestation has an invalid timestamp."
        if age < 0 or age > max_age_seconds:
            return False, f"MM2 direction attestation is outside the {max_age_seconds}s freshness window."
        return True, str(event.get("event_id", "attested"))
    return False, "No MM2 direction attestation event was found."


def post_promotion_kafka_checks(snapshot: KafkaSnapshot, source: str, target: str) -> dict[str, bool]:
    """Evaluate the Kafka gates needed to serve from an already-promoted target.

    The old source broker may be unreachable during a real regional outage. In
    that case the target's local broker and a verified local consumer-to-DB path
    are sufficient to move HTTP traffic; reverse MM2 is restored when the old
    source Region returns. If the old source is still reachable, MM2 must be up.
    """
    expected_direction = f"{target}_TO_{source}"
    return {
        "target_kafka_broker_ready": snapshot.broker_ready.get(target, False),
        "mm2_running_or_old_source_unavailable": (
            snapshot.mm2_running or not snapshot.broker_ready.get(source, False)
        ),
        "mm2_direction_is_reversed_for_new_active_region": snapshot.direction == expected_direction,
    }


class CrossLayerOrchestrator:
    def __init__(self, policy_path: Path):
        self.dr = DRController(policy_path)
        self.policy = self.dr.policy
        data_plane = self.policy["integration"]
        self.pg = PostgresAdapter(data_plane["postgres"])
        self.kafka = KafkaAdapter(data_plane["kafka"])
        self.data_plane = data_plane
        self.receipt_dir = self.dr.store.directory / "consumer-smoke"

    def status(self) -> dict[str, Any]:
        active = self.dr.router.current_target()
        regions = {region: self.dr.inspector.inspect(region) for region in REGIONS}
        pg = self.pg.inspect()
        kafka = self.kafka.inspect()
        return {
            "http_router_active": active,
            "http_regions": {region: asdict(report) for region, report in regions.items()},
            "postgres": asdict(pg),
            "kafka": asdict(kafka),
        }

    def plan(self, target: str) -> dict[str, Any]:
        if target not in REGIONS:
            raise OrchestrationError("Target must be A or B")
        current = self.dr.router.current_target()
        if current == target:
            raise OrchestrationError(f"Region {target} is already active; use the other Region as plan target")
        source = current
        pg = self.pg.inspect()
        kafka = self.kafka.inspect()
        target_http = self.dr.inspector.inspect(target)
        replication = self.kafka.replication_gate(source, target)
        max_lag = int(self.data_plane["postgres"]["max_wal_lag_bytes"])
        checks = {
            "router_active_matches_postgres_primary": pg.primary == source,
            "postgres_target_is_standby": pg.standby == target,
            "postgres_has_single_primary_and_standby": pg.primary is not None and pg.standby is not None and not any("Multiple PostgreSQL" in r or "No writable" in r for r in pg.reasons),
            "postgres_wal_lag_within_limit": pg.wal_lag_bytes is not None and pg.wal_lag_bytes <= max_lag,
            "postgres_no_open_transactions": pg.active_transactions == 0,
            "kafka_brokers_ready": kafka.brokers_ready,
            "mm2_running": kafka.mm2_running,
            "mm2_direction_matches_current_active_region": kafka.direction == replication["expected_direction"],
            "mirrored_topic_caught_up": replication["topic_caught_up"],
            "consumer_group_offsets_translated": replication["group_offsets_translated"],
            "http_target_healthy": target_http.healthy,
        }
        reasons = []
        for name, ok in checks.items():
            if not ok:
                reasons.append(name)
        reasons.extend(pg.reasons)
        reasons.extend(kafka.reasons)
        reasons.extend(replication["reasons"])
        reasons.extend(target_http.reasons)
        result = {
            "decision": "GO" if all(checks.values()) else "NO-GO",
            "source_region": source,
            "target_region": target,
            "checks": checks,
            "postgres": asdict(pg),
            "kafka": asdict(kafka),
            "kafka_replication": replication,
            "http_target": asdict(target_http),
            "blocking_reasons": list(dict.fromkeys(reasons)),
            "next_steps": [
                "Freeze source application producers and consumers; record the operator action.",
                f"Promote PostgreSQL Region {target} with the existing PostgreSQL failover runbook and its WAL gate.",
                f"Switch MM2 to {target}_TO_{source} only after source producers and the old consumer are stopped.",
                f"Run the integrated consumer against Kafka {target} and PostgreSQL {target}; verify the one-effect probe.",
                f"Run p7x-commit for Region {target}; HTTP is deliberately the final step.",
            ],
        }
        self.dr.store.event(
            "cross_layer_plan_evaluated", source_region=source, target_region=target,
            decision=result["decision"], checks=checks,
            blocking_reasons=result["blocking_reasons"],
        )
        return result

    def _receipt_valid(self, target: str) -> tuple[bool, str]:
        path = self.receipt_dir / f"region-{target}.json"
        if not path.exists():
            return False, f"No integrated consumer receipt for Region {target}; run p7x-consume after promotion."
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            verified_at = datetime.fromisoformat(str(payload["verified_at"]).replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - verified_at.astimezone(timezone.utc)).total_seconds()
            max_age = int(self.data_plane["consumer_receipt_max_age_seconds"])
            valid = (
                payload.get("verified") is True
                and payload.get("database_region") == target
                and payload.get("kafka_region") == target
                and payload.get("consumer_group") == self.data_plane["kafka"]["consumer_group"]
                and int(payload.get("delivered_messages", 0)) >= 1
                and payload.get("probe_metrics") == "1|1"
                and bool(payload.get("probe_idempotency_key"))
                and str(payload.get("probe_idempotency_key", "")).startswith(str(payload.get("run_id", "")) + "-probe-")
                and 0 <= age <= max_age
            )
            if not valid:
                return False, f"Integrated consumer receipt for Region {target} is stale or incomplete."
            return True, str(payload.get("run_id", "verified"))
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            return False, f"Cannot validate integrated consumer receipt: {exc}"

    def commit(self, target: str, approved: bool) -> dict[str, Any]:
        if target not in REGIONS:
            raise OrchestrationError("Target must be A or B")
        if not approved:
            raise OrchestrationError("Cross-layer commit requires explicit operator approval (--approve).")
        current = self.dr.router.current_target()
        if current == target:
            return {"changed": False, "from": current, "to": target, "reason": "already active"}
        source = current
        pg = self.pg.inspect()
        kafka = self.kafka.inspect()
        http_target = self.dr.inspector.inspect(target)
        receipt_ok, receipt_detail = self._receipt_valid(target)
        expected_direction = f"{target}_TO_{source}"
        attestation_ok, attestation_detail = validate_mm2_direction_attestation(
            self.dr.store.events_path,
            expected_direction,
            max_age_seconds=int(self.data_plane.get("operator_attestation_max_age_seconds", 3600)),
        )
        kafka_checks = post_promotion_kafka_checks(kafka, source, target)
        checks = {
            "postgres_target_is_unique_writable_primary": pg.primary == target and not any("Multiple PostgreSQL primaries" in r for r in pg.reasons),
            "postgres_no_open_transactions": pg.active_transactions == 0,
            **kafka_checks,
            "source_producer_freeze_and_old_consumer_stop_attested": attestation_ok,
            "integrated_kafka_to_postgres_consumer_verified": receipt_ok,
            "http_target_healthy": http_target.healthy,
        }
        if not all(checks.values()):
            failed = [name for name, ok in checks.items() if not ok]
            self.dr.store.event(
                "cross_layer_cutover_blocked", source_region=source, target_region=target,
                failed_checks=failed, postgres_primary=pg.primary,
                kafka_direction=kafka.direction, expected_kafka_direction=expected_direction,
                consumer_receipt=receipt_detail,
                operator_attestation=attestation_detail,
            )
            raise OrchestrationError(
                "Cross-layer cutover blocked: " + ", ".join(failed) + ". "
                + "; ".join(pg.reasons + kafka.reasons + http_target.reasons)
                + (f"; consumer: {receipt_detail}" if not receipt_ok else "")
                + (f"; operator attestation: {attestation_detail}" if not attestation_ok else "")
            )

        # The existing controller serializes the Router change, verifies the live
        # NGINX process and proxied response, performs rollback on failure and only
        # then writes its active-region state.
        result = self.dr.cutover(target, approved=True, reason="cross-layer data-plane gates verified")
        self.dr.store.event(
            "cross_layer_cutover_succeeded", source_region=source, target_region=target,
            postgres_primary=pg.primary, kafka_direction=kafka.direction,
            consumer_receipt=receipt_detail, response_marker=result.get("response_marker"),
        )
        return result


def print_json(value: dict[str, Any]) -> None:
    print(json.dumps(value, indent=2, sort_keys=True, default=str))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, default=ROOT / "config" / "phase7-policy.json")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="read-only status across HTTP, PostgreSQL and Kafka")
    plan = sub.add_parser("plan", help="read-only failover preflight and RPO/offset gates")
    plan.add_argument("--target", required=True, choices=REGIONS)
    commit = sub.add_parser("commit", help="move HTTP only after PostgreSQL/Kafka gates pass")
    commit.add_argument("--target", required=True, choices=REGIONS)
    commit.add_argument("--approve", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        orchestrator = CrossLayerOrchestrator(args.policy)
        if args.command == "status":
            print_json(orchestrator.status())
            return 0
        if args.command == "plan":
            plan = orchestrator.plan(args.target)
            print_json(plan)
            return 0 if plan["decision"] == "GO" else 2
        if args.command == "commit":
            result = orchestrator.commit(args.target, approved=args.approve)
            print_json(result)
            print(f"PASS: cross-layer gates verified; HTTP Router now serves Region {args.target}.")
            return 0
    except (ControllerError, OrchestrationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

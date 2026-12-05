"""Read-only Kafka/MM2 replication and translated-offset evidence."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .runner import Runner, SubprocessRunner

ROOT = Path(__file__).resolve().parents[2]
KAFKA_COMPOSE = ROOT / "deploy/kafka/compose.yaml"
KAFKA_ENV = ROOT / "deploy/kafka/.env"
MM2_CONFIG = ROOT / "deploy/kafka/config/mm2.properties"
DEFAULT_TOPIC = "dr.events.payments"
DEFAULT_GROUP = "dr-p7x-integrated-ledger"
DEFAULT_REPLICATED_TOPICS = (DEFAULT_TOPIC, "dr.events.replication-probe")


def _parse_env(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if raw and not raw.startswith("#") and "=" in raw:
            key, value = raw.split("=", 1)
            result[key.strip()] = value.strip().strip('"').strip("'")
    return result


@dataclass(frozen=True)
class PartitionOffset:
    topic: str
    partition: int
    offset: int


@dataclass(frozen=True)
class ConsumerOffset:
    topic: str
    partition: int
    current_offset: int
    log_end_offset: int | None
    lag: int | None
    consumer_id: str | None = None
    host: str | None = None
    client_id: str | None = None


@dataclass(frozen=True)
class ReplicationComparison:
    source_region: str
    target_region: str
    source_topic: str
    target_topic: str
    status: str
    source_offsets: dict[int, int]
    target_offsets: dict[int, int]
    source_earliest_offsets: dict[int, int]
    target_earliest_offsets: dict[int, int]
    source_log_records: dict[int, int]
    target_log_records: dict[int, int]
    lag_by_partition: dict[int, int]
    blockers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_region": self.source_region,
            "target_region": self.target_region,
            "source_topic": self.source_topic,
            "target_topic": self.target_topic,
            "status": self.status,
            "source_latest_offsets": {str(k): v for k, v in self.source_offsets.items()},
            "target_latest_offsets": {str(k): v for k, v in self.target_offsets.items()},
            "source_earliest_offsets": {str(k): v for k, v in self.source_earliest_offsets.items()},
            "target_earliest_offsets": {str(k): v for k, v in self.target_earliest_offsets.items()},
            "source_retained_records": {str(k): v for k, v in self.source_log_records.items()},
            "target_retained_records": {str(k): v for k, v in self.target_log_records.items()},
            "lag_by_partition": {str(k): v for k, v in self.lag_by_partition.items()},
            "mirror_lag_records_total": sum(self.lag_by_partition.values()),
            "blockers": list(self.blockers),
        }


class KafkaLabAdapter:
    def __init__(self, runner: Runner | None = None, *, root: Path = ROOT):
        self.root = Path(root)
        self.compose_file = self.root / "deploy/kafka/compose.yaml"
        self.env_file = self.root / "deploy/kafka/.env"
        self.mm2_file = self.root / "deploy/kafka/config/mm2.properties"
        self.runner = runner or SubprocessRunner(self.root)
        self.env = _parse_env(self.env_file)

    def _compose(self, *args: str, timeout: int = 40) -> str:
        argv = ["docker", "compose", "--project-name", "dr-kafka-multiregion"]
        if self.env_file.exists():
            argv += ["--env-file", str(self.env_file)]
        argv += ["-f", str(self.compose_file), *args]
        return self.runner.run(argv, timeout=timeout)

    def running_services(self) -> tuple[str, ...]:
        output = self._compose("ps", "--status", "running", "--services")
        return tuple(sorted(set(output.split())))

    def broker_ready(self, region: str) -> bool:
        region = region.upper()
        if region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        service = f"kafka-{region.lower()}"
        self._compose(
            "exec", "-T", service,
            "/opt/kafka/bin/kafka-broker-api-versions.sh",
            "--bootstrap-server", f"{service}:9092", timeout=30,
        )
        return True

    @staticmethod
    def parse_partition_offsets(text: str) -> dict[int, int]:
        values: dict[int, int] = {}
        for line in text.splitlines():
            parts = line.strip().split(":")
            if len(parts) < 3:
                continue
            try:
                partition, offset = int(parts[-2]), int(parts[-1])
            except ValueError:
                continue
            values[partition] = offset
        return values

    def topic_offsets(self, region: str, topic: str, *, time: int = -1) -> dict[int, int]:
        if time not in {-2, -1}:
            raise ValueError("only earliest (-2) and latest (-1) offsets are supported")
        region = region.upper()
        if region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        service = f"kafka-{region.lower()}"
        raw = self._compose(
            "exec", "-T", service, "/opt/kafka/bin/kafka-get-offsets.sh",
            "--bootstrap-server", f"{service}:9092", "--topic", topic,
            "--time", str(time), timeout=45,
        )
        return self.parse_partition_offsets(raw)

    @staticmethod
    def parse_consumer_group_offsets(text: str) -> dict[tuple[str, int], ConsumerOffset]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        header: list[str] | None = None
        result: dict[tuple[str, int], ConsumerOffset] = {}
        for line in lines:
            columns = re.split(r"\s+", line)
            upper = [item.upper() for item in columns]
            if "TOPIC" in upper and "PARTITION" in upper and "CURRENT-OFFSET" in upper:
                header = upper
                continue
            if header is None or len(columns) < len(header):
                continue
            record = dict(zip(header, columns))
            try:
                partition = int(record["PARTITION"])
                current = int(record["CURRENT-OFFSET"])
            except (ValueError, KeyError):
                # Kafka prints '-' for partitions without a committed offset.
                continue

            def optional_int(key: str) -> int | None:
                try:
                    return int(record.get(key, "-"))
                except (ValueError, TypeError):
                    return None

            topic = record["TOPIC"]
            result[(topic, partition)] = ConsumerOffset(
                topic=topic, partition=partition, current_offset=current,
                log_end_offset=optional_int("LOG-END-OFFSET"), lag=optional_int("LAG"),
                consumer_id=record.get("CONSUMER-ID"),
                host=record.get("HOST"),
                client_id=record.get("CLIENT-ID"),
            )
        return result

    def consumer_group_offsets(self, region: str, group: str = DEFAULT_GROUP) -> dict[tuple[str, int], ConsumerOffset]:
        region = region.upper()
        if region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}", group):
            raise ValueError("unsafe Kafka consumer group id")
        service = f"kafka-{region.lower()}"
        raw = self._compose(
            "exec", "-T", service, "/opt/kafka/bin/kafka-consumer-groups.sh",
            "--bootstrap-server", f"{service}:9092", "--describe", "--group", group,
            timeout=45,
        )
        return self.parse_consumer_group_offsets(raw)

    def mm2_direction(self) -> str | None:
        if not self.mm2_file.is_file():
            return None
        text = self.mm2_file.read_text(encoding="utf-8")
        enabled = []
        for direction in ("A->B", "B->A"):
            matches = re.findall(
                rf"(?m)^\s*{re.escape(direction)}\.enabled\s*=\s*(true|false)\s*$",
                text, re.IGNORECASE,
            )
            if matches and matches[-1].lower() == "true":
                enabled.append(direction.replace("->", "_TO_"))
        return enabled[0] if len(enabled) == 1 else None

    def inspect_region(self, region: str, topic: str = DEFAULT_TOPIC, group: str = DEFAULT_GROUP) -> dict[str, Any]:
        region = region.upper()
        if region not in {"A", "B"}:
            raise ValueError("region must be A or B")
        services = self.running_services()
        service = f"kafka-{region.lower()}"
        if service not in services:
            return {"region": region, "running": False, "error": f"{service} is not running"}
        ready = self.broker_ready(region)
        direction = self.mm2_direction()
        source_region = direction.split("_TO_", 1)[0] if direction and "_TO_" in direction else None
        observed_topic = f"{source_region}.{topic}" if source_region and region != source_region else topic
        latest = self.topic_offsets(region, observed_topic, time=-1)
        earliest = self.topic_offsets(region, observed_topic, time=-2)
        groups = self.consumer_group_offsets(region, group)
        selected_group = {
            f"{topic_name}:{partition}": asdict(value)
            for (topic_name, partition), value in groups.items() if topic_name == observed_topic
        }
        return {
            "region": region, "running": True, "broker_ready": ready,
            "base_topic": topic, "observed_topic": observed_topic,
            "latest_offsets": {str(k): v for k, v in latest.items()},
            "earliest_offsets": {str(k): v for k, v in earliest.items()},
            "consumer_group": group,
            "consumer_offsets": selected_group,
            "mm2_direction": direction,
        }

    def compare_replication(
        self, source_region: str, target_region: str, topic: str = DEFAULT_TOPIC,
    ) -> ReplicationComparison:
        """Compare retained record counts, not absolute offsets across clusters.

        MM2 remote topic offsets can be different after retention/recreation.
        A zero difference in retained log lengths is an operational progress
        check; it is not a record-by-record payload checksum.
        """
        source_region, target_region = source_region.upper(), target_region.upper()
        if source_region not in {"A", "B"} or target_region not in {"A", "B"} or source_region == target_region:
            raise ValueError("source and target must be different regions A/B")
        source_topic = topic
        target_topic = f"{source_region}.{topic}"
        blockers: list[str] = []
        source_latest = self.topic_offsets(source_region, source_topic, time=-1)
        source_earliest = self.topic_offsets(source_region, source_topic, time=-2)
        target_latest = self.topic_offsets(target_region, target_topic, time=-1)
        target_earliest = self.topic_offsets(target_region, target_topic, time=-2)
        if not source_latest or not source_earliest:
            blockers.append(f"source topic {source_topic} has no complete offset bounds in Region {source_region}")
        if not target_latest or not target_earliest:
            blockers.append(f"mirrored topic {target_topic} has no complete offset bounds in Region {target_region}")
        expected = set(source_latest)
        if expected != set(source_earliest) or expected != set(target_latest) or expected != set(target_earliest):
            blockers.append("source/mirrored topic partition sets are empty or differ across earliest/latest bounds")

        source_lengths: dict[int, int] = {}
        target_lengths: dict[int, int] = {}
        lag: dict[int, int] = {}
        for partition in sorted(expected & set(source_earliest) & set(target_latest) & set(target_earliest)):
            source_start, source_end = source_earliest[partition], source_latest[partition]
            target_start, target_end = target_earliest[partition], target_latest[partition]
            if source_end < source_start or target_end < target_start:
                blockers.append(f"partition {partition} has an invalid earliest/latest offset range")
                continue
            source_length = source_end - source_start
            target_length = target_end - target_start
            source_lengths[partition] = source_length
            target_lengths[partition] = target_length
            lag[partition] = abs(source_length - target_length)
            if lag[partition]:
                blockers.append(
                    f"partition {partition} retained log length differs: "
                    f"source={source_length}, target={target_length}"
                )

        complete = bool(expected) and len(source_lengths) == len(expected) and len(target_lengths) == len(expected)
        return ReplicationComparison(
            source_region=source_region, target_region=target_region,
            source_topic=source_topic, target_topic=target_topic,
            status="PASS" if complete and not blockers else "BLOCKED",
            source_offsets=source_latest, target_offsets=target_latest,
            source_earliest_offsets=source_earliest, target_earliest_offsets=target_earliest,
            source_log_records=source_lengths, target_log_records=target_lengths,
            lag_by_partition=lag, blockers=tuple(blockers),
        )

    def validate_translated_consumer_offsets(
        self, source_region: str, target_region: str, *, group: str = DEFAULT_GROUP,
        topic: str = DEFAULT_TOPIC,
    ) -> dict[str, Any]:
        """Validate MM2-synced group offsets using bounds and remaining lag.

        Numeric committed offsets need not be identical on source and remote
        clusters. The important comparison is remaining consumer lag after
        each cluster's own retained log end, with both commits in retained bounds.
        """
        source_region, target_region = source_region.upper(), target_region.upper()
        if source_region not in {"A", "B"} or target_region not in {"A", "B"} or source_region == target_region:
            raise ValueError("source and target must be different regions A/B")
        source_group = self.consumer_group_offsets(source_region, group)
        target_group = self.consumer_group_offsets(target_region, group)
        target_topic = f"{source_region}.{topic}"
        source_latest = self.topic_offsets(source_region, topic, time=-1)
        source_earliest = self.topic_offsets(source_region, topic, time=-2)
        target_latest = self.topic_offsets(target_region, target_topic, time=-1)
        target_earliest = self.topic_offsets(target_region, target_topic, time=-2)
        blockers: list[str] = []
        checks: list[dict[str, Any]] = []

        source_commits = {
            partition: value.current_offset
            for (topic_name, partition), value in source_group.items() if topic_name == topic
        }
        target_commits = {
            partition: value.current_offset
            for (topic_name, partition), value in target_group.items() if topic_name == target_topic
        }
        expected_partitions = set(source_latest)
        if not expected_partitions:
            blockers.append("source payment topic has no latest offsets")
        if expected_partitions != set(source_earliest):
            blockers.append("source payment topic earliest/latest partition sets differ")
        if expected_partitions != set(target_latest) or expected_partitions != set(target_earliest):
            blockers.append("mirrored payment topic partition sets differ from source")
        if not source_commits:
            blockers.append("source consumer group has no committed offsets for the payment topic")
        if not target_commits:
            blockers.append("target consumer group has no MM2-translated committed offsets for the mirrored payment topic")
        if set(source_commits) != set(target_commits):
            blockers.append("source and translated target consumer group partition sets differ")
        if not set(source_commits).issubset(expected_partitions):
            blockers.append("source consumer group contains commits for partitions absent from the payment topic")
        if not set(target_commits).issubset(expected_partitions):
            blockers.append("target consumer group contains translated commits for partitions absent from the mirrored payment topic")
        if set(source_commits) != set(target_commits):
            blockers.append("MM2 translated offsets do not cover the same committed partition set as the source group")

        target_active_members = sorted({
            value.consumer_id for (topic_name, _), value in target_group.items()
            if topic_name == target_topic and value.consumer_id not in {None, "", "-"}
        })
        if target_active_members:
            blockers.append(
                "target consumer group has active members; MM2 checkpoint synchronization evidence may be stale"
            )

        for partition in sorted(set(source_commits) | set(target_commits)):
            source_commit = source_commits.get(partition)
            target_commit = target_commits.get(partition)
            source_low, source_high = source_earliest.get(partition), source_latest.get(partition)
            target_low, target_high = target_earliest.get(partition), target_latest.get(partition)
            source_valid = (
                source_commit is not None and source_low is not None and source_high is not None
                and source_low <= source_commit <= source_high
            )
            target_valid = (
                target_commit is not None and target_low is not None and target_high is not None
                and target_low <= target_commit <= target_high
            )
            source_lag = source_high - source_commit if source_valid else None
            target_lag = target_high - target_commit if target_valid else None
            lag_matches = source_lag is not None and target_lag is not None and source_lag == target_lag
            checks.append({
                "partition": partition,
                "source_committed_offset": source_commit,
                "source_earliest": source_low,
                "source_latest": source_high,
                "source_lag_records": source_lag,
                "source_in_retained_bounds": source_valid,
                "target_translated_offset": target_commit,
                "target_earliest": target_low,
                "target_latest": target_high,
                "target_lag_records": target_lag,
                "target_in_retained_bounds": target_valid,
                "remaining_lag_matches": lag_matches,
            })
            if not source_valid:
                blockers.append(f"source consumer offset for partition {partition} is outside source retained bounds or missing")
            if not target_valid:
                blockers.append(f"translated consumer offset for partition {partition} is outside target retained bounds or missing")
            if source_valid and target_valid and not lag_matches:
                blockers.append(
                    f"translated consumer lag differs for partition {partition}: "
                    f"source={source_lag}, target={target_lag}"
                )

        return {
            "source_region": source_region,
            "target_region": target_region,
            "group": group,
            "source_topic": topic,
            "target_topic": target_topic,
            "status": "PASS" if checks and not blockers else "BLOCKED",
            "checks": checks,
            "source_active_members": sorted({
                value.consumer_id for (topic_name, _), value in source_group.items()
                if topic_name == topic and value.consumer_id not in {None, "", "-"}
            }),
            "target_active_members": target_active_members,
            "offset_coverage": {
                "topic_partitions": len(expected_partitions),
                "source_committed_partitions": len(source_commits),
                "target_translated_partitions": len(target_commits),
                "validated_partitions": len(checks),
                "note": "Only partitions with a source committed consumer offset require an MM2 translated offset; unconsumed topic partitions are not fabricated as committed.",
            },
            "blockers": blockers,
            "semantics": "source/target committed offsets are checked in each cluster's retained bounds and by equal remaining consumer lag; numeric offsets are not assumed identical. The target group must be inactive for an unambiguous MM2 checkpoint-sync acceptance.",
        }

    def kafka_acceptance(self, *, group: str = DEFAULT_GROUP) -> dict[str, Any]:
        """Read-only acceptance for active MM2 direction, both replicated topics and payment offsets."""
        blockers: list[str] = []
        direction = self.mm2_direction()
        if direction is None:
            return {
                "status": "BLOCKED", "mm2_direction": None,
                "blockers": ["MM2 config must enable exactly one replication direction"],
                "mutations_performed": False,
            }
        source_region, target_region = direction.split("_TO_", 1)
        running = self.running_services()
        mm2_running = "mm2" in running
        brokers: dict[str, bool] = {}
        for region in ("A", "B"):
            try:
                brokers[region] = self.broker_ready(region)
            except Exception:
                brokers[region] = False
        if not mm2_running:
            blockers.append("MirrorMaker 2 service is not running")
        if not all(brokers.values()):
            blockers.append("one or both Kafka brokers are not ready")

        topics: dict[str, Any] = {}
        for topic in DEFAULT_REPLICATED_TOPICS:
            try:
                comparison = self.compare_replication(source_region, target_region, topic)
                topics[topic] = comparison.to_dict()
                blockers.extend(f"{topic}: {item}" for item in comparison.blockers)
            except Exception as exc:
                topics[topic] = {"status": "UNKNOWN", "blockers": [str(exc)]}
                blockers.append(f"{topic}: replication inspection failed: {exc}")

        try:
            consumer_offsets = self.validate_translated_consumer_offsets(
                source_region, target_region, group=group, topic=DEFAULT_TOPIC,
            )
            blockers.extend(consumer_offsets["blockers"])
        except Exception as exc:
            consumer_offsets = {"status": "UNKNOWN", "checks": [], "blockers": [str(exc)]}
            blockers.append(f"consumer offset translation inspection failed: {exc}")

        replication_status = "PASS" if (
            mm2_running and all(brokers.values())
            and topics and all(item.get("status") == "PASS" for item in topics.values())
        ) else "BLOCKED"
        status = "PASS" if replication_status == "PASS" and consumer_offsets.get("status") == "PASS" else "BLOCKED"
        return {
            "status": status,
            "source_region": source_region,
            "target_region": target_region,
            "mm2_direction": direction,
            "mm2_running": mm2_running,
            "running_services": list(running),
            "broker_ready": brokers,
            "replication_status": replication_status,
            "topics": topics,
            "consumer_offsets": consumer_offsets,
            "blockers": blockers,
            "mutations_performed": False,
        }

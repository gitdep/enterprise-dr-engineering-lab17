"""Read-only Kafka/MM2 high-watermark and consumer-offset evidence."""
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


@dataclass(frozen=True)
class ReplicationComparison:
    source_region: str
    target_region: str
    source_topic: str
    target_topic: str
    status: str
    source_offsets: dict[int, int]
    target_offsets: dict[int, int]
    lag_by_partition: dict[int, int]
    blockers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_region": self.source_region, "target_region": self.target_region,
            "source_topic": self.source_topic, "target_topic": self.target_topic,
            "status": self.status,
            "source_offsets": {str(k): v for k, v in self.source_offsets.items()},
            "target_offsets": {str(k): v for k, v in self.target_offsets.items()},
            "lag_by_partition": {str(k): v for k, v in self.lag_by_partition.items()},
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
            if header is None:
                continue
            if len(columns) < len(header):
                continue
            record = dict(zip(header, columns))
            try:
                partition = int(record["PARTITION"])
                current = int(record["CURRENT-OFFSET"])
            except (ValueError, KeyError):
                continue
            def optional_int(key: str) -> int | None:
                value = record.get(key, "-")
                try:
                    return int(value)
                except (ValueError, TypeError):
                    return None
            topic = record["TOPIC"]
            result[(topic, partition)] = ConsumerOffset(
                topic=topic, partition=partition, current_offset=current,
                log_end_offset=optional_int("LOG-END-OFFSET"), lag=optional_int("LAG"),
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
            matches = re.findall(rf"(?m)^\s*{re.escape(direction)}\.enabled\s*=\s*(true|false)\s*$", text, re.IGNORECASE)
            if matches and matches[-1].lower() == "true":
                enabled.append(direction.replace("->", "_TO_"))
        return enabled[0] if len(enabled) == 1 else None

    def inspect_region(self, region: str, topic: str = DEFAULT_TOPIC, group: str = DEFAULT_GROUP) -> dict[str, Any]:
        region = region.upper()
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

    def compare_replication(self, source_region: str, target_region: str, topic: str = DEFAULT_TOPIC) -> ReplicationComparison:
        source_region, target_region = source_region.upper(), target_region.upper()
        if source_region not in {"A", "B"} or target_region not in {"A", "B"} or source_region == target_region:
            raise ValueError("source and target must be different regions A/B")
        source_topic = topic
        target_topic = f"{source_region}.{topic}"
        blockers: list[str] = []
        source_offsets = self.topic_offsets(source_region, source_topic, time=-1)
        target_offsets = self.topic_offsets(target_region, target_topic, time=-1)
        if not source_offsets:
            blockers.append(f"source topic {source_topic} has no latest offsets in Region {source_region}")
        if not target_offsets:
            blockers.append(f"mirrored topic {target_topic} has no latest offsets in Region {target_region}")
        if set(source_offsets) != set(target_offsets):
            blockers.append("source and mirrored topic partition sets differ")
        lag: dict[int, int] = {}
        for partition in sorted(set(source_offsets) & set(target_offsets)):
            delta = source_offsets[partition] - target_offsets[partition]
            lag[partition] = delta
            if delta < 0:
                blockers.append(f"mirrored partition {partition} is ahead of the source high watermark")
        return ReplicationComparison(
            source_region=source_region, target_region=target_region,
            source_topic=source_topic, target_topic=target_topic,
            status="PASS" if source_offsets and target_offsets and not blockers else "BLOCKED",
            source_offsets=source_offsets, target_offsets=target_offsets,
            lag_by_partition=lag, blockers=tuple(blockers),
        )

    def validate_translated_consumer_offsets(
        self, source_region: str, target_region: str, *, group: str = DEFAULT_GROUP,
        topic: str = DEFAULT_TOPIC,
    ) -> dict[str, Any]:
        source_region, target_region = source_region.upper(), target_region.upper()
        source_group = self.consumer_group_offsets(source_region, group)
        target_group = self.consumer_group_offsets(target_region, group)
        target_topic = f"{source_region}.{topic}"
        source_latest = self.topic_offsets(source_region, topic, time=-1)
        source_earliest = self.topic_offsets(source_region, topic, time=-2)
        target_latest = self.topic_offsets(target_region, target_topic, time=-1)
        target_earliest = self.topic_offsets(target_region, target_topic, time=-2)
        blockers: list[str] = []
        checks: list[dict[str, Any]] = []
        source_partitions = {
            partition: offset.current_offset
            for (topic_name, partition), offset in source_group.items() if topic_name == topic
        }
        target_partitions = {
            partition: offset.current_offset
            for (topic_name, partition), offset in target_group.items() if topic_name == target_topic
        }
        if not source_partitions:
            blockers.append("source consumer group has no committed offsets for the payment topic")
        if set(source_partitions) != set(target_partitions):
            blockers.append("source and translated target consumer group partition sets differ")
        for partition, offset in sorted(source_partitions.items()):
            lower = source_earliest.get(partition)
            upper = source_latest.get(partition)
            valid = lower is not None and upper is not None and lower <= offset <= upper
            checks.append({"partition": partition, "side": "source", "committed_offset": offset,
                           "earliest": lower, "latest": upper, "in_retained_bounds": valid})
            if not valid:
                blockers.append(f"source consumer offset for partition {partition} is outside source retained bounds")
        for partition, offset in sorted(target_partitions.items()):
            lower = target_earliest.get(partition)
            upper = target_latest.get(partition)
            valid = lower is not None and upper is not None and lower <= offset <= upper
            checks.append({"partition": partition, "side": "target", "translated_offset": offset,
                           "earliest": lower, "latest": upper, "in_retained_bounds": valid})
            if not valid:
                blockers.append(f"translated consumer offset for partition {partition} is outside target retained bounds")
        return {
            "source_region": source_region, "target_region": target_region,
            "group": group, "source_topic": topic, "target_topic": target_topic,
            "status": "PASS" if checks and not blockers else "BLOCKED",
            "checks": checks, "blockers": blockers,
        }

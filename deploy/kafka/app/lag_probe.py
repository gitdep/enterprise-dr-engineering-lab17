"""Controlled MirrorMaker 2 lag/RPO probe for the Phase 5A exercise."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

try:
    from confluent_kafka import Consumer, KafkaError, KafkaException, Producer, TopicPartition
except ImportError:  # Keep pure snapshot-comparison tests independent of the Kafka client wheel.
    Consumer = KafkaError = Producer = TopicPartition = None  # type: ignore[assignment]

    class KafkaException(Exception):
        pass

try:
    from app.event_contract import make_payment_event
except ModuleNotFoundError:  # Also support repository-root unit tests importing deploy.kafka.app.
    from .event_contract import make_payment_event


RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime | None = None) -> str:
    return (value or utc_now()).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp must include timezone: {value}")
    return parsed.astimezone(timezone.utc)


def validate_run_id(run_id: str) -> None:
    if not RUN_ID_RE.fullmatch(run_id):
        raise ValueError("run-id must be 1-64 characters: letters, digits, dot, underscore or hyphen")


def _write_json(path: str, value: dict[str, Any]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(destination)


def _produce(args: argparse.Namespace) -> int:
    if Producer is None:
        raise RuntimeError("confluent-kafka is required; run this command inside the dr-kafka-tools image")
    validate_run_id(args.run_id)
    if args.rate_per_sec <= 0 or args.max_duration_sec <= 0 or args.delivery_timeout_sec <= 0:
        raise ValueError("rate, max-duration and delivery-timeout must be greater than zero")

    stop_file = Path(args.stop_file)
    result_file = Path(args.result_file)
    if stop_file.exists():
        raise ValueError(f"stop file already exists: {stop_file}")
    if result_file.exists():
        raise ValueError(f"result file already exists: {result_file}")

    delivered: list[dict[str, Any]] = []
    failures: list[str] = []

    def on_delivery(error, message) -> None:
        if error is not None:
            failures.append(str(error))
            return
        delivered.append({"partition": message.partition(), "offset": message.offset()})

    producer = Producer(
        {
            "bootstrap.servers": args.bootstrap_servers,
            "client.id": f"p5a-lag-probe-{args.run_id[:32]}",
            "enable.idempotence": True,
            "acks": "all",
            "retries": 2147483647,
            "max.in.flight.requests.per.connection": 5,
            "compression.type": "zstd",
            "delivery.timeout.ms": int(args.delivery_timeout_sec * 1000),
        }
    )

    started_at = utc_now()
    started_mono = time.monotonic()
    interval = 1.0 / args.rate_per_sec
    next_send = started_mono
    sequence = 0
    stop_reason = "max_duration"

    try:
        while True:
            if stop_file.exists():
                stop_reason = "controlled_stop"
                break
            elapsed = time.monotonic() - started_mono
            if elapsed >= args.max_duration_sec:
                break

            now = time.monotonic()
            if now < next_send:
                producer.poll(0)
                time.sleep(min(next_send - now, 0.05))
                continue

            event = make_payment_event(
                event_id=str(uuid4()),
                idempotency_key=f"{args.run_id}-{sequence}",
                account_id=f"p5a-{args.run_id[:48]}",
                amount_minor=args.amount_minor,
                currency=args.currency,
            )
            event["dr_probe_run_id"] = args.run_id
            event["dr_probe_seq"] = sequence
            event["dr_probe_sent_at"] = event["occurred_at"]

            payload = json.dumps(event, separators=(",", ":")).encode("utf-8")
            while True:
                try:
                    producer.produce(
                        args.topic,
                        key=event["account_id"].encode("utf-8"),
                        value=payload,
                        headers=[
                            ("dr_probe_run_id", args.run_id.encode("utf-8")),
                            ("dr_probe_seq", str(sequence).encode("ascii")),
                        ],
                        on_delivery=on_delivery,
                    )
                    break
                except BufferError:
                    producer.poll(0.1)

            sequence += 1
            producer.poll(0)
            next_send += interval
            # Do not emit a catch-up burst if the local producer is briefly delayed.
            if next_send < time.monotonic() - interval:
                next_send = time.monotonic() + interval

        remaining = producer.flush(args.delivery_timeout_sec)
        if remaining:
            failures.append(f"{remaining} message(s) remained queued after flush timeout")
    except Exception as exc:  # Persist an actionable result for the detached runner.
        failures.append(f"producer exception: {type(exc).__name__}: {exc}")
        producer.flush(min(args.delivery_timeout_sec, 10.0))

    finished_at = utc_now()
    result = {
        "run_id": args.run_id,
        "topic": args.topic,
        "bootstrap_servers": args.bootstrap_servers,
        "rate_per_sec": args.rate_per_sec,
        "stop_reason": stop_reason,
        "attempted_count": sequence,
        "delivered_count": len(delivered),
        "delivery_failures": failures,
        "started_at": iso_utc(started_at),
        "finished_at": iso_utc(finished_at),
        "duration_seconds": round((finished_at - started_at).total_seconds(), 3),
        "delivered_offsets": delivered,
    }
    _write_json(args.result_file, result)
    print(json.dumps(result, sort_keys=True), flush=True)
    return 1 if failures or len(delivered) != sequence else 0


def snapshot_topic(bootstrap_servers: str, topic: str, run_id: str, timeout_sec: float) -> dict[str, Any]:
    """Read a stable per-partition high-watermark snapshot and select one probe run."""
    if Consumer is None or TopicPartition is None or KafkaError is None:
        raise RuntimeError("confluent-kafka is required; run this command inside the dr-kafka-tools image")
    validate_run_id(run_id)
    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap_servers,
            "group.id": f"p5a-snapshot-{uuid4().hex}",
            "client.id": "p5a-offset-snapshot",
            "enable.auto.commit": False,
            "enable.partition.eof": True,
            "auto.offset.reset": "earliest",
            "isolation.level": "read_committed",
            "socket.timeout.ms": int(timeout_sec * 1000),
        }
    )

    records: list[dict[str, Any]] = []
    partition_highs: dict[int, int] = {}
    deadline = time.monotonic() + timeout_sec
    try:
        metadata = consumer.list_topics(topic=topic, timeout=min(timeout_sec, 15.0))
        topic_metadata = metadata.topics.get(topic)
        if topic_metadata is None or topic_metadata.error is not None:
            raise RuntimeError(f"topic {topic!r} is unavailable on {bootstrap_servers}")

        assignments: list[TopicPartition] = []
        for partition_id in sorted(topic_metadata.partitions):
            partition = TopicPartition(topic, partition_id)
            low, high = consumer.get_watermark_offsets(partition, timeout=min(timeout_sec, 15.0), cached=False)
            partition_highs[partition_id] = high
            if high > low:
                assignments.append(TopicPartition(topic, partition_id, low))

        pending = {assignment.partition for assignment in assignments}
        if assignments:
            consumer.assign(assignments)
        else:
            pending.clear()

        while pending:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"timed out scanning {topic}; unfinished partitions={sorted(pending)}")
            message = consumer.poll(0.5)
            if message is None:
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    pending.discard(message.partition())
                    continue
                raise KafkaException(message.error())

            partition_id = message.partition()
            if message.offset() + 1 >= partition_highs.get(partition_id, 0):
                pending.discard(partition_id)

            try:
                event = json.loads(message.value().decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if event.get("dr_probe_run_id") != run_id:
                continue
            sequence = event.get("dr_probe_seq")
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
                continue
            occurred_at = event.get("dr_probe_sent_at") or event.get("occurred_at")
            records.append(
                {
                    "sequence": sequence,
                    "event_id": event.get("event_id"),
                    "occurred_at": occurred_at,
                    "partition": partition_id,
                    "offset": message.offset(),
                }
            )
    finally:
        consumer.close()

    records.sort(key=lambda record: (record["sequence"], record["partition"], record["offset"]))
    return {
        "run_id": run_id,
        "topic": topic,
        "bootstrap_servers": bootstrap_servers,
        "captured_at": iso_utc(),
        "partition_high_watermarks": {str(key): value for key, value in sorted(partition_highs.items())},
        "record_count": len(records),
        "records": records,
    }


def _snapshot(args: argparse.Namespace) -> int:
    snapshot = snapshot_topic(args.bootstrap_servers, args.topic, args.run_id, args.timeout_sec)
    encoded = json.dumps(snapshot, indent=2, sort_keys=True) + "\n"
    if args.output_file:
        _write_json(args.output_file, snapshot)
    print(encoded, end="")
    return 0


def _load_snapshot(path: str, expected_run_id: str) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if value.get("run_id") != expected_run_id:
        raise ValueError(f"snapshot {path} contains run_id={value.get('run_id')!r}, expected {expected_run_id!r}")
    if not isinstance(value.get("records"), list):
        raise ValueError(f"snapshot {path} is missing records[]")
    return value


def _record_identity_matches(source_record: dict[str, Any], target_record: dict[str, Any]) -> bool:
    """Verify a mirrored probe sequence still identifies the same source event."""
    return (
        source_record.get("event_id") == target_record.get("event_id")
        and source_record.get("occurred_at") == target_record.get("occurred_at")
    )


def baseline_replication_status(
    source: dict[str, Any], target: dict[str, Any]
) -> dict[str, Any]:
    """Check that a frozen source baseline exists at target, allowing newer live records.

    During the baseline gate the producer is intentionally still running. The target can
    legitimately contain sequences newer than the frozen source snapshot, so those are
    not "unexpected" and must not block the gate.
    """
    if source.get("run_id") != target.get("run_id"):
        raise ValueError("source and target snapshots must use the same run_id")
    source_records = source["records"]
    target_records = target["records"]
    source_by_seq = {record["sequence"]: record for record in source_records}
    target_by_seq = {record["sequence"]: record for record in target_records}
    missing = sorted(set(source_by_seq) - set(target_by_seq))
    mismatched = sorted(
        sequence
        for sequence in set(source_by_seq).intersection(target_by_seq)
        if not _record_identity_matches(source_by_seq[sequence], target_by_seq[sequence])
    )
    duplicate_source_sequences = len(source_by_seq) != len(source_records)
    duplicate_target_sequences = len(target_by_seq) != len(target_records)
    return {
        "run_id": source["run_id"],
        "source_baseline_count": len(source_records),
        "target_visible_count": len(target_records),
        "baseline_missing_sequences": missing,
        "baseline_mismatched_sequences": mismatched,
        "target_sequences_beyond_baseline": sorted(set(target_by_seq) - set(source_by_seq)),
        "duplicate_source_sequences": duplicate_source_sequences,
        "duplicate_target_sequences": duplicate_target_sequences,
        "is_baseline_replicated": (
            not missing and not mismatched and not duplicate_source_sequences and not duplicate_target_sequences
        ),
    }


def compare_snapshots(
    source: dict[str, Any], target: dict[str, Any], *, as_of: datetime | None = None
) -> dict[str, Any]:
    if source.get("run_id") != target.get("run_id"):
        raise ValueError("source and target snapshots must use the same run_id")
    source_records = source["records"]
    target_records = target["records"]
    source_by_seq = {record["sequence"]: record for record in source_records}
    target_by_seq = {record["sequence"]: record for record in target_records}
    source_sequences = set(source_by_seq)
    target_sequences = set(target_by_seq)
    missing = sorted(source_sequences - target_sequences)
    unexpected = sorted(target_sequences - source_sequences)
    mismatched = sorted(
        sequence
        for sequence in source_sequences.intersection(target_sequences)
        if not _record_identity_matches(source_by_seq[sequence], target_by_seq[sequence])
    )
    latest_source = source_by_seq[max(source_by_seq)] if source_by_seq else None
    latest_target = target_by_seq[max(target_by_seq)] if target_by_seq else None

    snapshot_at = parse_timestamp(target["captured_at"]) if target.get("captured_at") else utc_now()
    failure_at = as_of
    if failure_at is not None and (failure_at.tzinfo is None or failure_at.utcoffset() is None):
        raise ValueError("as_of/failure_at must be timezone-aware")

    # Event age is always meaningful as a snapshot diagnostic. It is only an RPO
    # observation when the caller supplies the actual simulated failure timestamp.
    target_event_age: float | None = None
    rpo_seconds: float | None = None
    rpo_reference: str | None = None
    event_time_lag: float | None = None
    if latest_target:
        target_event_age = max(
            0.0, (snapshot_at - parse_timestamp(latest_target["occurred_at"])).total_seconds()
        )
        if failure_at is not None:
            rpo_seconds = max(
                0.0, (failure_at - parse_timestamp(latest_target["occurred_at"])).total_seconds()
            )
            rpo_reference = "newest_replicated_probe_event_at_explicit_failure_time"
    elif source_records and failure_at is not None:
        earliest_source = min(source_records, key=lambda record: record["sequence"])
        rpo_seconds = max(
            0.0, (failure_at - parse_timestamp(earliest_source["occurred_at"])).total_seconds()
        )
        rpo_reference = "probe_start_no_replicated_probe_event"
    if latest_source and latest_target:
        event_time_lag = max(
            0.0,
            (parse_timestamp(latest_source["occurred_at"]) - parse_timestamp(latest_target["occurred_at"])).total_seconds(),
        )

    return {
        "run_id": source["run_id"],
        "source_topic": source.get("topic"),
        "target_topic": target.get("topic"),
        "source_count": len(source_sequences),
        "target_count": len(target_sequences),
        "source_latest_sequence": max(source_sequences) if source_sequences else None,
        "target_latest_sequence": max(target_sequences) if target_sequences else None,
        "events_not_replicated": len(missing),
        "missing_sequences": missing,
        "unexpected_target_sequences": unexpected,
        "mismatched_sequences": mismatched,
        "potential_data_loss_events_on_permanent_source_loss": len(missing),
        "rpo_seconds_at_failure": round(rpo_seconds, 3) if rpo_seconds is not None else None,
        "rpo_reference": rpo_reference,
        "latest_target_event_age_seconds_at_snapshot": round(target_event_age, 3) if target_event_age is not None else None,
        "source_to_target_event_timestamp_lag_seconds": round(event_time_lag, 3) if event_time_lag is not None else None,
        "latest_source_event_at": latest_source.get("occurred_at") if latest_source else None,
        "latest_target_event_at": latest_target.get("occurred_at") if latest_target else None,
        "failure_at": iso_utc(failure_at) if failure_at is not None else None,
        "measured_at": iso_utc(failure_at or snapshot_at),
        "is_caught_up": (
            not missing and not unexpected and not mismatched
            and len(source_sequences) == len(source_records)
            and len(target_sequences) == len(target_records)
        ),
    }


def _compare(args: argparse.Namespace) -> int:
    source = _load_snapshot(args.source_file, args.run_id)
    target = _load_snapshot(args.target_file, args.run_id)
    failure_at = parse_timestamp(args.failure_at) if args.failure_at else None
    report = compare_snapshots(source, target, as_of=failure_at)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def _wait_catchup(args: argparse.Namespace) -> int:
    source = _load_snapshot(args.source_file, args.run_id)
    started = time.monotonic()
    deadline = started + args.timeout_sec
    last_report: dict[str, Any] | None = None

    last_error: str | None = None
    while time.monotonic() < deadline:
        try:
            target = snapshot_topic(args.target_bootstrap_servers, args.target_topic, args.run_id, args.scan_timeout_sec)
            if args.allow_target_ahead:
                last_report = baseline_replication_status(source, target)
                ready = last_report["is_baseline_replicated"]
            else:
                last_report = compare_snapshots(source, target)
                ready = last_report["is_caught_up"]
            last_error = None
            if ready:
                last_report["catchup_seconds"] = round(time.monotonic() - started, 3)
                print(json.dumps(last_report, indent=2, sort_keys=True))
                return 0
        except (KafkaException, OSError, RuntimeError, TimeoutError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(args.poll_interval_sec)

    report = last_report or {"run_id": args.run_id}
    if args.allow_target_ahead:
        report["is_baseline_replicated"] = False
    else:
        report["is_caught_up"] = False
    report["catchup_seconds"] = round(time.monotonic() - started, 3)
    report["catchup_timeout_sec"] = args.timeout_sec
    if last_error:
        report["last_scan_error"] = last_error
    print(json.dumps(report, indent=2, sort_keys=True))
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)

    produce = subparsers.add_parser("produce", help="produce a continuous marked event stream until stop-file")
    produce.add_argument("--bootstrap-servers", default="kafka-a:9092")
    produce.add_argument("--topic", default="dr.events.payments")
    produce.add_argument("--run-id", required=True)
    produce.add_argument("--rate-per-sec", type=float, default=5.0)
    produce.add_argument("--amount-minor", type=int, default=12500)
    produce.add_argument("--currency", default="VND")
    produce.add_argument("--stop-file", required=True)
    produce.add_argument("--result-file", required=True)
    produce.add_argument("--max-duration-sec", type=float, default=180.0)
    produce.add_argument("--delivery-timeout-sec", type=float, default=30.0)
    produce.set_defaults(func=_produce)

    snapshot = subparsers.add_parser("snapshot", help="snapshot all records for a probe run up to topic high-watermarks")
    snapshot.add_argument("--bootstrap-servers", required=True)
    snapshot.add_argument("--topic", required=True)
    snapshot.add_argument("--run-id", required=True)
    snapshot.add_argument("--timeout-sec", type=float, default=120.0)
    snapshot.add_argument("--output-file")
    snapshot.set_defaults(func=_snapshot)

    compare = subparsers.add_parser("compare", help="compare source and target probe snapshots")
    compare.add_argument("--run-id", required=True)
    compare.add_argument("--source-file", required=True)
    compare.add_argument("--target-file", required=True)
    compare.add_argument(
        "--failure-at",
        help="explicit timezone-aware timestamp for the simulated Region A loss; without it, RPO is not reported",
    )
    compare.set_defaults(func=_compare)

    wait = subparsers.add_parser("wait-catchup", help="wait until the target contains every source probe sequence")
    wait.add_argument("--run-id", required=True)
    wait.add_argument("--source-file", required=True)
    wait.add_argument("--target-bootstrap-servers", required=True)
    wait.add_argument("--target-topic", required=True)
    wait.add_argument("--timeout-sec", type=float, default=120.0)
    wait.add_argument("--scan-timeout-sec", type=float, default=30.0)
    wait.add_argument("--poll-interval-sec", type=float, default=2.0)
    wait.add_argument(
        "--allow-target-ahead",
        action="store_true",
        help="baseline gate mode: allow newer target sequences beyond the frozen source baseline",
    )
    wait.set_defaults(func=_wait_catchup)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except (KafkaException, OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f"Phase 5A probe failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

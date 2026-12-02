"""Pure helpers for controlled Kafka B→A failback configuration and reports."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _set_property(lines: list[str], key: str, value: str) -> None:
    pattern = re.compile(r"^\s*" + re.escape(key) + r"\s*=")
    replacement = f"{key} = {value}"
    for index, line in enumerate(lines):
        if pattern.match(line):
            lines[index] = replacement
            return
    lines.append(replacement)


def _java_properties_regex(value: str) -> str:
    """Escape a literal topic/group for Java .properties and Java regex parsing."""
    return re.escape(value).replace(r"\-", "-").replace("\\", "\\\\")


def render_mm2_config(
    base_text: str, *, direction: str, topic: str, group_id: str, forward_topic_pattern: str | None = None
) -> str:
    """Render exactly one MM2 flow, with DefaultReplicationPolicy cycle protection.

    direction is 'B_TO_A' for reverse replication or 'A_TO_B' for the return flow.
    The topic and group are exact-match filters, not broad production allow-lists.
    """
    if direction not in {"A_TO_B", "B_TO_A"}:
        raise ValueError("direction must be A_TO_B or B_TO_A")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}", topic):
        raise ValueError("topic contains unsupported characters")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}", group_id):
        raise ValueError("group_id contains unsupported characters")

    lines = base_text.splitlines()
    active = "B->A" if direction == "B_TO_A" else "A->B"
    inactive = "A->B" if direction == "B_TO_A" else "B->A"
    _set_property(lines, "A->B.enabled", "true" if active == "A->B" else "false")
    _set_property(lines, "B->A.enabled", "true" if active == "B->A" else "false")

    topic_regex = "^" + _java_properties_regex(topic) + "$"
    if direction == "A_TO_B" and forward_topic_pattern:
        topic_regex = f"(?:{forward_topic_pattern})|(?:^{_java_properties_regex(topic)}$)"
    group_regex = "^" + _java_properties_regex(group_id) + "$"

    for flow in (active,):
        _set_property(lines, f"{flow}.topics", topic_regex)
        _set_property(lines, f"{flow}.groups", group_regex)
        _set_property(lines, f"{flow}.groups.exclude", "console-consumer-.*,connect-.*,__.*")
        _set_property(lines, f"{flow}.replication.factor", "1")
        _set_property(lines, f"{flow}.emit.heartbeats.enabled", "true")
        _set_property(lines, f"{flow}.emit.checkpoints.enabled", "true")
        _set_property(lines, f"{flow}.emit.checkpoints.interval.seconds", "2")
        _set_property(lines, f"{flow}.sync.group.offsets.enabled", "true")
        _set_property(lines, f"{flow}.sync.group.offsets.interval.seconds", "2")
        _set_property(lines, f"{flow}.emit.offset-syncs.enabled", "true")
        _set_property(lines, f"{flow}.offset-syncs.topic.location", "target")
        _set_property(lines, f"{flow}.offset-syncs.topic.replication.factor", "1")
        _set_property(lines, f"{flow}.checkpoints.topic.replication.factor", "1")
        _set_property(lines, f"{flow}.heartbeats.topic.replication.factor", "1")
        _set_property(lines, f"{flow}.offset.lag.max", "1")
        _set_property(lines, f"{flow}.refresh.topics.interval.seconds", "2")
        _set_property(lines, f"{flow}.refresh.groups.interval.seconds", "2")

    # Ensure the disabled direction cannot keep an old broad filter enabled.
    _set_property(lines, f"{inactive}.enabled", "false")
    _set_property(lines, "replication.policy.class", "org.apache.kafka.connect.mirror.DefaultReplicationPolicy")
    return "\n".join(lines).rstrip() + "\n"


def build_failback_report(
    *, run_id: str, source_topic: str, remote_topic: str, group_id: str,
    event_count: int, b_prefix_count: int, b_offset: int, a_offset_before_takeover: int,
    a_offset_after_takeover: int, source_snapshot: dict[str, Any], target_snapshot: dict[str, Any],
    db_metrics: dict[str, int], return_source_topic: str, return_remote_topic: str,
    return_source_count: int, return_target_count: int, checks: dict[str, bool],
) -> dict[str, Any]:
    source_sequences = {r["sequence"] for r in source_snapshot.get("records", [])}
    target_sequences = {r["sequence"] for r in target_snapshot.get("records", [])}
    missing = sorted(source_sequences - target_sequences)
    unexpected = sorted(target_sequences - source_sequences)
    mismatched = []
    target_by_seq = {r["sequence"]: r for r in target_snapshot.get("records", [])}
    for record in source_snapshot.get("records", []):
        other = target_by_seq.get(record["sequence"])
        if other and (other.get("event_id") != record.get("event_id") or other.get("occurred_at") != record.get("occurred_at")):
            mismatched.append(record["sequence"])
    checks = dict(checks)
    checks.update({
        "reverse_topic_contains_all_b_origin_events": (
            not missing and not unexpected and not mismatched
            and len(source_sequences) == event_count and len(target_sequences) == event_count
        ),
        "a_offset_was_translated_before_consumer_takeover": a_offset_before_takeover == b_offset == b_prefix_count,
        "a_consumer_completed_the_remainder": a_offset_after_takeover == event_count,
        "database_contains_one_effect_per_b_origin_event": db_metrics.get("payment_effects", -1) == event_count,
        "database_processed_event_count_matches_effect_count": db_metrics.get("processed_events", -1) == event_count,
        "database_delivery_attempts_match_event_count": db_metrics.get("delivery_attempts", -1) == event_count,
        "a_to_b_return_stream_caught_up": return_source_count == return_target_count,
    })
    return {
        "run_id": run_id,
        "scenario": "controlled_kafka_failback_B_to_A_then_restore_A_to_B",
        "source_region": "B",
        "target_region": "A",
        "source_topic": source_topic,
        "remote_topic_in_a": remote_topic,
        "consumer_group": group_id,
        "event_count": event_count,
        "b_prefix_consumed_before_failback": b_prefix_count,
        "b_committed_offset_before_reverse_replication": b_offset,
        "a_translated_offset_before_takeover": a_offset_before_takeover,
        "a_committed_offset_after_takeover": a_offset_after_takeover,
        "source_count": len(source_sequences),
        "target_count": len(target_sequences),
        "missing_sequences": missing,
        "unexpected_sequences": unexpected,
        "mismatched_sequences": sorted(set(mismatched)),
        "payment_database_metrics": db_metrics,
        "return_direction": "A_TO_B",
        "return_source_topic": return_source_topic,
        "return_remote_topic_in_b": return_remote_topic,
        "return_source_count": return_source_count,
        "return_target_count": return_target_count,
        "checks": checks,
        "passed": all(checks.values()),
        "important_note": (
            "B-origin events remain on the B.<topic> remote topic in A; this lab does not flatten or rewrite them into an existing A-local topic. "
            "The application must consume/migrate that imported stream before retiring it. New A-origin events use a distinct A-local return topic."
        ),
    }

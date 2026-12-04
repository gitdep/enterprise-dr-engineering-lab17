"""Kafka subscription helpers for active/standby topic consumption."""

from __future__ import annotations

import re


def parse_topics(single_topic: str, multi_topics: str | None = None) -> list[str]:
    """Return a validated, de-duplicated topic list for regional takeover."""
    raw = multi_topics if multi_topics is not None else single_topic
    topics = [item.strip() for item in raw.split(",") if item.strip()]
    if not topics:
        raise ValueError("at least one Kafka topic is required")
    invalid = [topic for topic in topics if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,248}", topic)]
    if invalid:
        raise ValueError(f"invalid Kafka topic name(s): {invalid}")
    if len(set(topics)) != len(topics):
        raise ValueError("Kafka topic list contains duplicates")
    return topics

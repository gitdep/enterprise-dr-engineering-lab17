"""Typed models for Phase 9 authority, quorum and lease decisions.

These models are a deterministic single-host lab simulation. They are not a
replacement for a distributed consensus system or provider-level fencing.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


VALID_REGIONS = frozenset({"A", "B"})


def parse_aware_time(value: str, field_name: str = "timestamp") -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone")
    return parsed.astimezone(timezone.utc)


def format_time(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class QuorumConfig:
    voter_ids: tuple[str, ...] = ("voter-a", "voter-b", "voter-c")
    lease_seconds: int = 30
    max_clock_skew_seconds: int = 2
    max_vote_age_seconds: int = 30

    def __post_init__(self) -> None:
        normalized = tuple(v.strip() for v in self.voter_ids)
        if not normalized or any(not v for v in normalized):
            raise ValueError("voter_ids must contain non-empty voter identities")
        if len(set(normalized)) != len(normalized):
            raise ValueError("voter_ids must be unique")
        if len(normalized) < 3 or len(normalized) % 2 == 0:
            raise ValueError("local quorum profile requires an odd voter count of at least three")
        if self.lease_seconds <= 0 or self.max_clock_skew_seconds < 0 or self.max_vote_age_seconds <= 0:
            raise ValueError("invalid quorum timing configuration")
        if self.lease_seconds <= 2 * self.max_clock_skew_seconds:
            raise ValueError("lease_seconds must exceed twice the clock-skew margin")
        object.__setattr__(self, "voter_ids", normalized)

    @property
    def quorum_size(self) -> int:
        return len(self.voter_ids) // 2 + 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "voter_ids": list(self.voter_ids),
            "voter_count": len(self.voter_ids),
            "quorum_size": self.quorum_size,
            "lease_seconds": self.lease_seconds,
            "max_clock_skew_seconds": self.max_clock_skew_seconds,
            "max_vote_age_seconds": self.max_vote_age_seconds,
        }


@dataclass(frozen=True)
class VoteReceipt:
    voter_id: str
    candidate_region: str
    term: int
    granted_at: str

    def __post_init__(self) -> None:
        if not self.voter_id.strip():
            raise ValueError("voter_id must be non-empty")
        if self.candidate_region not in VALID_REGIONS:
            raise ValueError("candidate_region must be A or B")
        if self.term <= 0:
            raise ValueError("term must be positive")
        parse_aware_time(self.granted_at, "granted_at")

    def to_dict(self) -> dict[str, Any]:
        return {"voter_id": self.voter_id, "candidate_region": self.candidate_region,
                "term": self.term, "granted_at": self.granted_at}


@dataclass(frozen=True)
class AuthorityLease:
    lease_id: str
    cluster_id: str
    holder_region: str
    term: int
    epoch: int
    fencing_token: int
    issued_at: str
    expires_at: str
    voters: tuple[str, ...]
    quorum_size: int

    def __post_init__(self) -> None:
        if not self.lease_id.strip() or not self.cluster_id.strip():
            raise ValueError("lease_id and cluster_id must be non-empty")
        if self.holder_region not in VALID_REGIONS:
            raise ValueError("holder_region must be A or B")
        if min(self.term, self.epoch, self.fencing_token, self.quorum_size) <= 0:
            raise ValueError("term, epoch, fencing_token and quorum_size must be positive")
        issued = parse_aware_time(self.issued_at, "issued_at")
        expires = parse_aware_time(self.expires_at, "expires_at")
        if expires <= issued:
            raise ValueError("lease expires_at must be later than issued_at")
        if len(set(self.voters)) != len(self.voters) or len(self.voters) < self.quorum_size:
            raise ValueError("lease voter evidence does not satisfy its quorum size")

    def to_dict(self) -> dict[str, Any]:
        return {"lease_id": self.lease_id, "cluster_id": self.cluster_id,
                "holder_region": self.holder_region, "term": self.term, "epoch": self.epoch,
                "fencing_token": self.fencing_token, "issued_at": self.issued_at,
                "expires_at": self.expires_at, "voters": list(self.voters),
                "quorum_size": self.quorum_size}

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "AuthorityLease":
        return cls(lease_id=value["lease_id"], cluster_id=value["cluster_id"],
                   holder_region=value["holder_region"], term=int(value["term"]),
                   epoch=int(value["epoch"]), fencing_token=int(value["fencing_token"]),
                   issued_at=value["issued_at"], expires_at=value["expires_at"],
                   voters=tuple(value["voters"]), quorum_size=int(value["quorum_size"]))

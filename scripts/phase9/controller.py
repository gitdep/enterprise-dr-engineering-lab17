"""Quorum-driven authority controller for the Phase 9 local lab."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from .models import AuthorityLease, QuorumConfig, format_time, parse_aware_time, VALID_REGIONS
from .store import AuthorityStore, FencingRejected


class QuorumAuthorityController:
    """Coordinates simulated voter records and issues short-lived leases.

    Voter IDs are logical test participants persisted in one SQLite file. This
    proves the quorum contract in tests, not distributed fault tolerance.
    """
    def __init__(self, store: AuthorityStore, config: QuorumConfig | None = None, *, cluster_id: str = "dr-local"):
        self.store = store
        self.config = config or store.config
        if self.config != store.config:
            raise ValueError("controller and store quorum configurations must match")
        if not cluster_id.strip():
            raise ValueError("cluster_id must be non-empty")
        self.cluster_id = cluster_id

    def elect(self, candidate_region: str, term: int, *, available_voters: Iterable[str] | None = None,
              now: str | None = None) -> AuthorityLease:
        if candidate_region not in VALID_REGIONS:
            raise ValueError("candidate_region must be A or B")
        stamp = now or format_time(datetime.now(timezone.utc))
        voters = self.config.voter_ids if available_voters is None else tuple(available_voters)
        unknown = set(voters) - set(self.config.voter_ids)
        if unknown:
            raise ValueError(f"unknown voters supplied: {sorted(unknown)}")
        for voter_id in sorted(set(voters)):
            self.store.cast_vote(voter_id, candidate_region, term, now=stamp)
        return self.store.grant_lease(candidate_region, term, cluster_id=self.cluster_id, now=stamp)

    def validate_writer_observation(self, observed_writer_regions: Iterable[str], lease: AuthorityLease | None = None) -> None:
        selected = lease or self.store.current_lease()
        observed = tuple(observed_writer_regions)
        if selected is None:
            raise FencingRejected("cannot reconcile writers without an authority lease")
        if len(observed) != 1:
            raise FencingRejected(f"expected exactly one observed writer; found {len(observed)}")
        if observed[0] != selected.holder_region:
            raise FencingRejected(
                f"observed writer {observed[0]} conflicts with lease holder {selected.holder_region}"
            )

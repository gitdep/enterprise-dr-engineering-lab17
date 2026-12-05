"""Deterministic Local Lab authority and fencing exercise suite."""
from __future__ import annotations

import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .controller import QuorumAuthorityController
from .fencing import WriteAdmissionGate, WriterClaim
from .models import QuorumConfig, format_time
from .store import AuthorityStore, FencingRejected, LeaseConflict, QuorumNotReached, VoteRejected


@dataclass(frozen=True)
class ExerciseResult:
    scenario: str
    passed: bool
    expected: str
    observed: str
    details: dict[str, Any]


def run_authority_exercise(database: str | Path | None = None) -> dict[str, Any]:
    config = QuorumConfig(lease_seconds=30, max_clock_skew_seconds=2, max_vote_age_seconds=120)
    base = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
    stamp = format_time(base)
    results: list[ExerciseResult] = []
    holder: Any = tempfile.TemporaryDirectory(prefix="dr-phase9-") if database is None else None
    db = Path(database) if database is not None else Path(holder.name) / "authority.db"
    try:
        store = AuthorityStore(db, config)
        controller = QuorumAuthorityController(store, config)

        lease_a = controller.elect("A", 1, available_voters=("voter-a", "voter-b"), now=stamp)
        results.append(ExerciseResult("majority_quorum_grants_epoch", lease_a.epoch == 1 and len(lease_a.voters) == 2,
            "A granted epoch 1 with 2/3 votes", f"region={lease_a.holder_region}, epoch={lease_a.epoch}, votes={len(lease_a.voters)}",
            {"lease": lease_a.to_dict()}))

        try:
            controller.elect("B", 2, available_voters=("voter-a",), now=stamp)
            minority_passed, observed = False, "lease unexpectedly granted"
        except QuorumNotReached as exc:
            minority_passed, observed = True, str(exc)
        results.append(ExerciseResult("minority_cannot_grant_authority", minority_passed,
            "1/3 vote cannot grant", observed, {}))

        try:
            controller.elect("B", 2, available_voters=("voter-a", "voter-b"), now=stamp)
            early_passed, early_observed = False, "early takeover unexpectedly granted"
        except LeaseConflict as exc:
            early_passed, early_observed = True, str(exc)
        results.append(ExerciseResult("old_lease_blocks_early_takeover", early_passed,
            "new region waits beyond old lease plus skew", early_observed, {}))

        claim_a = WriterClaim("A", lease_a.epoch, lease_a.fencing_token, "dr_writer_a")
        accepted = WriteAdmissionGate(store).authorize(claim_a, now=format_time(base + timedelta(seconds=5)))
        results.append(ExerciseResult("current_epoch_and_token_authorized", accepted.epoch == lease_a.epoch,
            "current A claim is admitted", f"accepted epoch {accepted.epoch}", {}))

        takeover_time = base + timedelta(seconds=config.lease_seconds + config.max_clock_skew_seconds)
        lease_b = controller.elect("B", 2, available_voters=("voter-a", "voter-b"), now=format_time(takeover_time))
        stale_rejected = False
        try:
            WriteAdmissionGate(store).authorize(claim_a, now=format_time(takeover_time + timedelta(seconds=1)))
        except FencingRejected:
            stale_rejected = True
        results.append(ExerciseResult("stale_region_token_rejected", stale_rejected and lease_b.epoch > lease_a.epoch,
            "old A token rejected after B obtains higher epoch", f"new holder={lease_b.holder_region}, epoch={lease_b.epoch}",
            {"old_epoch": lease_a.epoch, "new_epoch": lease_b.epoch}))

        skew_denied = False
        near_expiry = datetime.fromisoformat(lease_b.expires_at) - timedelta(seconds=config.max_clock_skew_seconds)
        try:
            store.authorize_write("B", lease_b.epoch, lease_b.fencing_token, now=format_time(near_expiry))
        except FencingRejected:
            skew_denied = True
        results.append(ExerciseResult("lease_skew_margin_denies_near_expiry_write", skew_denied,
            "write denied at safety margin", "denied" if skew_denied else "authorized", {}))

        conflicting_rejected = False
        try:
            controller.validate_writer_observation(("A", "B"), lease_b)
        except FencingRejected:
            conflicting_rejected = True
        results.append(ExerciseResult("conflicting_writer_observation_fails_closed", conflicting_rejected,
            "two observed writers rejected", "rejected" if conflicting_rejected else "accepted", {}))

        reopened = AuthorityStore(db, config)
        persisted = reopened.current_lease()
        integrity = reopened.integrity_check()
        journal_ok = bool(persisted and persisted.epoch == lease_b.epoch and integrity["ok"])
        results.append(ExerciseResult("authority_epoch_and_journal_survive_reopen", journal_ok,
            "highest epoch and event journal persist", f"epoch={persisted.epoch if persisted else None}; integrity={integrity['ok']}",
            {"integrity": integrity, "events": len(reopened.list_events())}))

        try:
            reopened.cast_vote("voter-a", "A", 2, now=format_time(takeover_time))
            double_vote_rejected = False
        except VoteRejected:
            double_vote_rejected = True
        results.append(ExerciseResult("voter_cannot_double_vote_in_term", double_vote_rejected,
            "same voter cannot change candidate in one term", "rejected" if double_vote_rejected else "accepted", {}))

        return {"suite": "phase9-local-authority-and-fencing", "passed": all(r.passed for r in results),
            "scenarios": [r.__dict__ for r in results],
            "limitations": [
                "voters are logical records sharing one SQLite database on one host",
                "does not implement distributed consensus, network partition handling or leader election across nodes",
                "does not execute cloud/provider STONITH or physical power fencing",
                "PostgreSQL SQL trigger contract is not applied to a live database by this command",
                "does not modify PostgreSQL, Kafka, Kubernetes, Docker or HTTP Router",
            ]}
    finally:
        if holder is not None:
            holder.cleanup()

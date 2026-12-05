"""SQLite-backed single-host simulator for voter records and authority leases."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from .models import AuthorityLease, QuorumConfig, VoteReceipt, format_time, parse_aware_time, VALID_REGIONS


class AuthorityStoreError(RuntimeError):
    """Base authority-store error."""


class VoteRejected(AuthorityStoreError):
    """A voter cannot safely cast the requested vote."""


class QuorumNotReached(AuthorityStoreError):
    """The candidate did not collect a majority of configured votes."""


class LeaseConflict(AuthorityStoreError):
    """An existing lease or monotonic term prevents a new grant."""


class FencingRejected(AuthorityStoreError):
    """The presented writer claim is stale, expired or unauthorized."""


class AuthorityStore:
    """Local durable authority model; voter rows share one SQLite database.

    This store is intentionally not represented as a distributed DCS. It exists
    to test state transitions, uniqueness, epochs and fail-closed behavior.
    """
    SCHEMA_VERSION = 1

    def __init__(self, database: str | Path, config: QuorumConfig | None = None):
        self.database = Path(database).expanduser().resolve()
        self.config = config or QuorumConfig()
        self.database.parent.mkdir(parents=True, exist_ok=True)
        if self.database.exists() and self.database.is_dir():
            raise AuthorityStoreError(f"database path is a directory: {self.database}")
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.database), timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    def _initialize(self) -> None:
        conn = self._connect()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise AuthorityStoreError(f"SQLite refused WAL mode: {mode}")
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > self.SCHEMA_VERSION:
                raise AuthorityStoreError(f"unsupported newer schema version {version}")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS authority_meta (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    last_term INTEGER NOT NULL,
                    last_epoch INTEGER NOT NULL,
                    voter_ids_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS authority_votes (
                    voter_id TEXT NOT NULL,
                    term INTEGER NOT NULL,
                    candidate_region TEXT NOT NULL CHECK(candidate_region IN ('A','B')),
                    granted_at TEXT NOT NULL,
                    PRIMARY KEY(voter_id, term)
                );
                CREATE TABLE IF NOT EXISTS authority_lease (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    lease_id TEXT NOT NULL,
                    cluster_id TEXT NOT NULL,
                    holder_region TEXT NOT NULL CHECK(holder_region IN ('A','B')),
                    term INTEGER NOT NULL,
                    epoch INTEGER NOT NULL,
                    fencing_token INTEGER NOT NULL,
                    issued_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    voters_json TEXT NOT NULL,
                    quorum_size INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS authority_events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS authority_events_no_update
                    BEFORE UPDATE ON authority_events
                    BEGIN SELECT RAISE(ABORT, 'authority event journal is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS authority_events_no_delete
                    BEFORE DELETE ON authority_events
                    BEGIN SELECT RAISE(ABORT, 'authority event journal is append-only'); END;
            """)
            saved = conn.execute("SELECT voter_ids_json FROM authority_meta WHERE singleton=1").fetchone()
            configured = json.dumps(list(self.config.voter_ids), separators=(",", ":"))
            if saved is None:
                conn.execute("INSERT INTO authority_meta VALUES (1, 0, 0, ?)", (configured,))
            elif saved[0] != configured:
                raise AuthorityStoreError("configured voter set differs from the persisted voter set")
            conn.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")
        finally:
            conn.close()

    @staticmethod
    def _append_event(conn: sqlite3.Connection, event_type: str, payload: dict[str, Any], occurred_at: str) -> None:
        conn.execute("INSERT INTO authority_events(event_type, occurred_at, payload_json) VALUES(?,?,?)",
                     (event_type, occurred_at, json.dumps(payload, sort_keys=True, separators=(",", ":"))))

    def cast_vote(self, voter_id: str, candidate_region: str, term: int, *, now: str) -> VoteReceipt:
        if voter_id not in self.config.voter_ids:
            raise VoteRejected(f"unknown voter: {voter_id}")
        if candidate_region not in VALID_REGIONS or term <= 0:
            raise VoteRejected("invalid candidate region or term")
        stamp = format_time(parse_aware_time(now, "now"))
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute("SELECT * FROM authority_votes WHERE voter_id=? AND term=?",
                                    (voter_id, term)).fetchone()
            if previous:
                if previous["candidate_region"] != candidate_region:
                    raise VoteRejected(f"voter {voter_id} already voted for {previous['candidate_region']} in term {term}")
                conn.commit()
                return VoteReceipt(voter_id, candidate_region, term, previous["granted_at"])
            highest = conn.execute("SELECT COALESCE(MAX(term),0) FROM authority_votes WHERE voter_id=?",
                                   (voter_id,)).fetchone()[0]
            meta = conn.execute("SELECT last_term FROM authority_meta WHERE singleton=1").fetchone()
            highest = max(int(highest), int(meta[0]))
            if term <= highest:
                raise VoteRejected(f"stale term {term}; voter requires term greater than {highest}")
            conn.execute("INSERT INTO authority_votes VALUES(?,?,?,?)",
                         (voter_id, term, candidate_region, stamp))
            self._append_event(conn, "VOTE_GRANTED", {"voter_id": voter_id,
                "candidate_region": candidate_region, "term": term}, stamp)
            conn.commit()
            return VoteReceipt(voter_id, candidate_region, term, stamp)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def grant_lease(self, candidate_region: str, term: int, *, cluster_id: str, now: str) -> AuthorityLease:
        if candidate_region not in VALID_REGIONS or not cluster_id.strip() or term <= 0:
            raise LeaseConflict("invalid candidate, cluster_id or term")
        current_time = parse_aware_time(now, "now")
        stamp = format_time(current_time)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            meta = conn.execute("SELECT * FROM authority_meta WHERE singleton=1").fetchone()
            if term <= int(meta["last_term"]):
                raise LeaseConflict(f"term {term} must exceed persisted term {meta['last_term']}")
            rows = conn.execute("SELECT voter_id, granted_at FROM authority_votes WHERE term=? AND candidate_region=?",
                                (term, candidate_region)).fetchall()
            valid_voters: list[str] = []
            for row in rows:
                age = (current_time - parse_aware_time(row["granted_at"], "vote.granted_at")).total_seconds()
                if age < -self.config.max_clock_skew_seconds:
                    continue
                if age <= self.config.max_vote_age_seconds:
                    valid_voters.append(row["voter_id"])
            valid_voters = sorted(set(valid_voters))
            if len(valid_voters) < self.config.quorum_size:
                raise QuorumNotReached(f"candidate has {len(valid_voters)} fresh votes; quorum is {self.config.quorum_size}")
            prior = conn.execute("SELECT * FROM authority_lease WHERE singleton=1").fetchone()
            if prior:
                safe_takeover_time = parse_aware_time(prior["expires_at"], "lease.expires_at") + timedelta(
                    seconds=self.config.max_clock_skew_seconds)
                if current_time < safe_takeover_time:
                    raise LeaseConflict("previous lease has not expired beyond the clock-skew safety margin")
            epoch = int(meta["last_epoch"]) + 1
            fencing_token = epoch
            expires = current_time + timedelta(seconds=self.config.lease_seconds)
            lease = AuthorityLease(str(uuid.uuid4()), cluster_id, candidate_region, term, epoch,
                fencing_token, stamp, format_time(expires), tuple(valid_voters), self.config.quorum_size)
            conn.execute("INSERT INTO authority_lease VALUES(1,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET "
                "lease_id=excluded.lease_id, cluster_id=excluded.cluster_id, holder_region=excluded.holder_region, "
                "term=excluded.term, epoch=excluded.epoch, fencing_token=excluded.fencing_token, "
                "issued_at=excluded.issued_at, expires_at=excluded.expires_at, voters_json=excluded.voters_json, "
                "quorum_size=excluded.quorum_size",
                (lease.lease_id, lease.cluster_id, lease.holder_region, lease.term, lease.epoch,
                 lease.fencing_token, lease.issued_at, lease.expires_at,
                 json.dumps(list(lease.voters), separators=(",", ":")), lease.quorum_size))
            conn.execute("UPDATE authority_meta SET last_term=?, last_epoch=? WHERE singleton=1",
                         (term, epoch))
            self._append_event(conn, "LEASE_GRANTED", lease.to_dict(), stamp)
            conn.commit()
            return lease
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def current_lease(self) -> AuthorityLease | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM authority_lease WHERE singleton=1").fetchone()
            if row is None:
                return None
            return AuthorityLease(row["lease_id"], row["cluster_id"], row["holder_region"],
                row["term"], row["epoch"], row["fencing_token"], row["issued_at"],
                row["expires_at"], tuple(json.loads(row["voters_json"])), row["quorum_size"])
        finally:
            conn.close()

    def authorize_write(self, region: str, epoch: int, fencing_token: int, *, now: str) -> AuthorityLease:
        lease = self.current_lease()
        if lease is None:
            raise FencingRejected("no authority lease has been granted")
        if region != lease.holder_region:
            raise FencingRejected(f"region {region} is not the current lease holder {lease.holder_region}")
        if epoch != lease.epoch or fencing_token != lease.fencing_token:
            raise FencingRejected("stale or mismatched epoch/fencing token")
        current_time = parse_aware_time(now, "now")
        safe_expiry = parse_aware_time(lease.expires_at, "lease.expires_at") - timedelta(
            seconds=self.config.max_clock_skew_seconds)
        if current_time >= safe_expiry:
            raise FencingRejected("lease is expired or inside the clock-skew safety margin")
        return lease

    def list_events(self, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM authority_events WHERE sequence>? ORDER BY sequence",
                                (after_sequence,)).fetchall()
            return [{"sequence": row["sequence"], "event_type": row["event_type"],
                     "occurred_at": row["occurred_at"], "payload": json.loads(row["payload_json"])}
                    for row in rows]
        finally:
            conn.close()

    def integrity_check(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            integrity = [r[0] for r in conn.execute("PRAGMA integrity_check")]
            fk = [tuple(r) for r in conn.execute("PRAGMA foreign_key_check")]
            return {"ok": integrity == ["ok"] and not fk, "integrity_check": integrity,
                    "foreign_key_errors": fk, "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
                    "schema_version": int(conn.execute("PRAGMA user_version").fetchone()[0])}
        finally:
            conn.close()

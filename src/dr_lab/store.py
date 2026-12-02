from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64
INITIAL_ACCOUNTS = {
    "alice": 1_000_000,  # 10,000.00 in minor units
    "bob": 0,
    "merchant": 0,
}


class DRLabError(RuntimeError):
    """Expected lab control or consistency error."""


@dataclass(frozen=True)
class Transfer:
    tx_id: str
    idempotency_key: str
    seq: int
    from_account: str
    to_account: str
    amount_minor: int
    epoch: int
    created_at: str
    prev_hash: str
    event_hash: str


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def canonical_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def db_path(home: Path, region: str) -> Path:
    return home / "regions" / region / "ledger.sqlite3"


def connect(home: Path, region: str) -> sqlite3.Connection:
    path = db_path(home, region)
    if not path.exists():
        raise DRLabError(f"Region {region} has not been initialized: {path}")
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


def initialize_region(home: Path, region: str) -> None:
    path = db_path(home, region)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT PRIMARY KEY,
                opening_balance_minor INTEGER NOT NULL CHECK(opening_balance_minor >= 0)
            );
            CREATE TABLE IF NOT EXISTS transactions (
                tx_id TEXT PRIMARY KEY,
                idempotency_key TEXT NOT NULL UNIQUE,
                seq INTEGER NOT NULL UNIQUE,
                from_account TEXT NOT NULL,
                to_account TEXT NOT NULL,
                amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
                epoch INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS ledger_entries (
                entry_id TEXT PRIMARY KEY,
                tx_id TEXT NOT NULL REFERENCES transactions(tx_id),
                account_id TEXT NOT NULL REFERENCES accounts(account_id),
                direction TEXT NOT NULL CHECK(direction IN ('DEBIT', 'CREDIT')),
                amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
                seq INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ledger_account_seq
              ON ledger_entries(account_id, seq);
            CREATE TABLE IF NOT EXISTS outbox (
                event_id TEXT PRIMARY KEY,
                tx_id TEXT NOT NULL REFERENCES transactions(tx_id),
                seq INTEGER NOT NULL,
                payload_json TEXT NOT NULL,
                published INTEGER NOT NULL DEFAULT 0 CHECK(published IN (0,1))
            );
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        for account_id, opening in INITIAL_ACCOUNTS.items():
            conn.execute(
                "INSERT OR IGNORE INTO accounts(account_id, opening_balance_minor) VALUES(?,?)",
                (account_id, opening),
            )
        conn.execute("INSERT OR IGNORE INTO metadata(key,value) VALUES('last_seq','0')")
        conn.execute(
            "INSERT OR IGNORE INTO metadata(key,value) VALUES('last_hash',?)", (GENESIS_HASH,)
        )
        conn.commit()
    finally:
        conn.close()


def metadata(conn: sqlite3.Connection) -> tuple[int, str]:
    rows = dict(conn.execute("SELECT key,value FROM metadata").fetchall())
    return int(rows["last_seq"]), rows["last_hash"]


def balance(conn: sqlite3.Connection, account_id: str) -> int:
    row = conn.execute(
        "SELECT opening_balance_minor FROM accounts WHERE account_id=?", (account_id,)
    ).fetchone()
    if row is None:
        raise DRLabError(f"Unknown account: {account_id}")
    credits = conn.execute(
        "SELECT COALESCE(SUM(amount_minor),0) FROM ledger_entries "
        "WHERE account_id=? AND direction='CREDIT'", (account_id,)
    ).fetchone()[0]
    debits = conn.execute(
        "SELECT COALESCE(SUM(amount_minor),0) FROM ledger_entries "
        "WHERE account_id=? AND direction='DEBIT'", (account_id,)
    ).fetchone()[0]
    return int(row[0]) + int(credits) - int(debits)


def get_transfer_by_key(conn: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM transactions WHERE idempotency_key=?", (key,)).fetchone()


def _insert_transfer(conn: sqlite3.Connection, tx: Transfer) -> None:
    payload = {
        "tx_id": tx.tx_id,
        "idempotency_key": tx.idempotency_key,
        "seq": tx.seq,
        "from_account": tx.from_account,
        "to_account": tx.to_account,
        "amount_minor": tx.amount_minor,
        "epoch": tx.epoch,
        "created_at": tx.created_at,
        "prev_hash": tx.prev_hash,
    }
    expected_hash = canonical_hash(payload)
    if expected_hash != tx.event_hash:
        raise DRLabError(f"Event hash mismatch for transaction {tx.tx_id}")

    last_seq, last_hash = metadata(conn)
    if tx.seq != last_seq + 1:
        raise DRLabError(
            f"Sequence gap: target expects seq {last_seq + 1}, received {tx.seq}"
        )
    if tx.prev_hash != last_hash:
        raise DRLabError(f"Hash-chain mismatch at sequence {tx.seq}")

    if balance(conn, tx.from_account) < tx.amount_minor:
        raise DRLabError(f"Insufficient funds in {tx.from_account}")

    conn.execute(
        """INSERT INTO transactions
        (tx_id,idempotency_key,seq,from_account,to_account,amount_minor,epoch,created_at,prev_hash,event_hash)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            tx.tx_id, tx.idempotency_key, tx.seq, tx.from_account, tx.to_account,
            tx.amount_minor, tx.epoch, tx.created_at, tx.prev_hash, tx.event_hash,
        ),
    )
    conn.execute(
        "INSERT INTO ledger_entries VALUES(?,?,?,?,?,?)",
        (f"{tx.tx_id}:debit", tx.tx_id, tx.from_account, "DEBIT", tx.amount_minor, tx.seq),
    )
    conn.execute(
        "INSERT INTO ledger_entries VALUES(?,?,?,?,?,?)",
        (f"{tx.tx_id}:credit", tx.tx_id, tx.to_account, "CREDIT", tx.amount_minor, tx.seq),
    )
    event_payload = json.dumps(payload | {"event_hash": tx.event_hash}, sort_keys=True)
    conn.execute(
        "INSERT INTO outbox(event_id,tx_id,seq,payload_json,published) VALUES(?,?,?,?,0)",
        (tx.tx_id, tx.tx_id, tx.seq, event_payload),
    )
    conn.execute("UPDATE metadata SET value=? WHERE key='last_seq'", (str(tx.seq),))
    conn.execute("UPDATE metadata SET value=? WHERE key='last_hash'", (tx.event_hash,))


def create_transfer(
    home: Path,
    region: str,
    expected_epoch: int,
    tx_id: str,
    idempotency_key: str,
    from_account: str,
    to_account: str,
    amount_minor: int,
) -> dict[str, Any]:
    from .control import load_control

    control = load_control(home)
    if not control["writes_enabled"]:
        raise DRLabError(f"Writes are frozen (phase={control['phase']})")
    if not control["regions"][region]["available"]:
        raise DRLabError(f"Region {region} is unavailable")
    if region != control["active_region"]:
        raise DRLabError(
            f"Region {region} is not the active writer; active={control['active_region']}"
        )
    if expected_epoch != control["epoch"]:
        raise DRLabError(
            f"Stale writer epoch {expected_epoch}; current epoch is {control['epoch']}"
        )
    if from_account == to_account:
        raise DRLabError("Source and destination accounts must differ")
    if amount_minor <= 0:
        raise DRLabError("amount_minor must be positive")

    conn = connect(home, region)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = get_transfer_by_key(conn, idempotency_key)
        if existing:
            conn.commit()
            return {"duplicate": True, "transaction": dict(existing)}
        last_seq, last_hash = metadata(conn)
        payload = {
            "tx_id": tx_id,
            "idempotency_key": idempotency_key,
            "seq": last_seq + 1,
            "from_account": from_account,
            "to_account": to_account,
            "amount_minor": amount_minor,
            "epoch": expected_epoch,
            "created_at": utc_now(),
            "prev_hash": last_hash,
        }
        tx = Transfer(**payload, event_hash=canonical_hash(payload))
        _insert_transfer(conn, tx)
        conn.commit()
        return {"duplicate": False, "transaction": payload | {"event_hash": tx.event_hash}}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def fetch_transfers_after(home: Path, region: str, seq: int) -> list[Transfer]:
    conn = connect(home, region)
    try:
        rows = conn.execute("SELECT * FROM transactions WHERE seq>? ORDER BY seq", (seq,)).fetchall()
        return [Transfer(**dict(row)) for row in rows]
    finally:
        conn.close()


def replicate(home: Path, source: str, target: str) -> int:
    from .control import load_control

    control = load_control(home)
    if not control["regions"][source]["available"]:
        raise DRLabError(f"Source region {source} is unavailable")
    if not control["regions"][target]["available"]:
        raise DRLabError(f"Target region {target} is unavailable")
    if source == target:
        raise DRLabError("Source and target regions must differ")
    source_conn = connect(home, source)
    target_conn = connect(home, target)
    try:
        target_seq, _ = metadata(target_conn)
        source_seq, _ = metadata(source_conn)
        if target_seq > source_seq:
            raise DRLabError("Target is ahead of source; refusing unsafe replication")
        rows = source_conn.execute(
            "SELECT * FROM transactions WHERE seq>? ORDER BY seq", (target_seq,)
        ).fetchall()
        copied = 0
        target_conn.execute("BEGIN IMMEDIATE")
        for row in rows:
            tx = Transfer(**dict(row))
            _insert_transfer(target_conn, tx)
            copied += 1
        target_conn.commit()
        return copied
    except Exception:
        target_conn.rollback()
        raise
    finally:
        source_conn.close()
        target_conn.close()


def validate_region(home: Path, region: str) -> dict[str, Any]:
    conn = connect(home, region)
    try:
        last_seq, last_hash = metadata(conn)
        rows = conn.execute("SELECT * FROM transactions ORDER BY seq").fetchall()
        expected_seq = 1
        expected_prev = GENESIS_HASH
        for row in rows:
            payload = {
                "tx_id": row["tx_id"],
                "idempotency_key": row["idempotency_key"],
                "seq": row["seq"],
                "from_account": row["from_account"],
                "to_account": row["to_account"],
                "amount_minor": row["amount_minor"],
                "epoch": row["epoch"],
                "created_at": row["created_at"],
                "prev_hash": row["prev_hash"],
            }
            if row["seq"] != expected_seq:
                raise DRLabError(f"Sequence gap in {region}: expected {expected_seq}")
            if row["prev_hash"] != expected_prev:
                raise DRLabError(f"Previous hash mismatch in {region} at seq {expected_seq}")
            if canonical_hash(payload) != row["event_hash"]:
                raise DRLabError(f"Event hash mismatch in {region} at seq {expected_seq}")
            expected_prev = row["event_hash"]
            expected_seq += 1
        if last_seq != len(rows) or last_hash != expected_prev:
            raise DRLabError(f"Metadata watermark mismatch in region {region}")
        sum_debits = conn.execute(
            "SELECT COALESCE(SUM(amount_minor),0) FROM ledger_entries WHERE direction='DEBIT'"
        ).fetchone()[0]
        sum_credits = conn.execute(
            "SELECT COALESCE(SUM(amount_minor),0) FROM ledger_entries WHERE direction='CREDIT'"
        ).fetchone()[0]
        entry_count = conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
        if sum_debits != sum_credits:
            raise DRLabError(f"Ledger is not balanced in region {region}")
        if entry_count != last_seq * 2:
            raise DRLabError(f"Ledger entry count mismatch in region {region}")
        balances = {
            row["account_id"]: balance(conn, row["account_id"])
            for row in conn.execute("SELECT account_id FROM accounts").fetchall()
        }
        return {
            "region": region,
            "valid": True,
            "transactions": last_seq,
            "last_hash": last_hash,
            "debits_minor": int(sum_debits),
            "credits_minor": int(sum_credits),
            "ledger_entries": int(entry_count),
            "balances_minor": balances,
        }
    finally:
        conn.close()


def region_summary(home: Path, region: str) -> dict[str, Any]:
    conn = connect(home, region)
    try:
        seq, last_hash = metadata(conn)
        return {
            "region": region,
            "transactions": seq,
            "last_hash": last_hash,
            "balances_minor": {
                row["account_id"]: balance(conn, row["account_id"])
                for row in conn.execute("SELECT account_id FROM accounts").fetchall()
            },
        }
    finally:
        conn.close()



def reseed_region_from_source(home: Path, source: str, target: str) -> None:
    """Rebuild a non-writer region from the current authoritative source.

    Used when the old primary has divergent/unreplicated history after a data-loss
    failover. The operation is safe only while writes are frozen and target is
    not the active writer.
    """
    from .control import load_control

    control = load_control(home)
    if source != control["active_region"]:
        raise DRLabError("Reseed source must be the current active writer")
    if target == control["active_region"]:
        raise DRLabError("Refusing to reseed the active writer")
    if control["writes_enabled"]:
        raise DRLabError("Reseed requires writes to be frozen")
    if not control["regions"][target]["available"]:
        raise DRLabError(f"Target region {target} is unavailable")

    source_path = db_path(home, source)
    target_path = db_path(home, target)
    temp_path = target_path.with_suffix(".reseed.tmp.sqlite3")
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(temp_path) + suffix)
        if candidate.exists():
            candidate.unlink()

    source_conn = sqlite3.connect(source_path)
    target_conn = sqlite3.connect(temp_path)
    try:
        source_conn.backup(target_conn)
        target_conn.commit()
    finally:
        target_conn.close()
        source_conn.close()

    # Replace only after a complete SQLite backup has been written and closed.
    for suffix in ("-wal", "-shm"):
        candidate = Path(str(target_path) + suffix)
        if candidate.exists():
            candidate.unlink()
    os.replace(temp_path, target_path)

def backup_region(home: Path, region: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    source = connect(home, region)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()

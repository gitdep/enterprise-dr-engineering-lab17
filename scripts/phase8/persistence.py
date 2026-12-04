"""SQLite-backed durable workflow and action persistence for the local DR lab.

The store persists Phase 8.1 domain models and their append-only event journal.
It does not execute infrastructure actions or establish writer authority.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .models import (
    Action,
    ActionStatus,
    ApprovalStatus,
    ExecutionStage,
    Workflow,
    WorkflowStatus,
    WorkflowType,
    utc_now,
)


SCHEMA_VERSION = 1


class PersistenceError(RuntimeError):
    """Base error for the Phase 8.2 workflow store."""


class WorkflowNotFound(PersistenceError):
    """Raised when a requested workflow does not exist."""


class ActionNotFound(PersistenceError):
    """Raised when a requested action does not exist."""


class VersionConflict(PersistenceError):
    """Raised when optimistic concurrency detects a stale version."""


class IdempotencyConflict(PersistenceError):
    """Raised when an idempotency key is already owned by another action."""


class UnsupportedSchemaVersion(PersistenceError):
    """Raised when the database was created by a newer store implementation."""


def _json_dumps(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise PersistenceError(f"value is not JSON serializable: {exc}") from exc


def _workflow_from_row(row: sqlite3.Row) -> Workflow:
    return Workflow(
        workflow_id=row["workflow_id"],
        workflow_type=WorkflowType(row["workflow_type"]),
        source_region=row["source_region"],
        target_region=row["target_region"],
        status=WorkflowStatus(row["status"]),
        stage=ExecutionStage(row["stage"]),
        approval_status=ApprovalStatus(row["approval_status"]),
        approval_actor=row["approval_actor"],
        approval_reason=row["approval_reason"],
        reason=row["reason"],
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _action_from_row(row: sqlite3.Row) -> Action:
    result = json.loads(row["result_json"]) if row["result_json"] is not None else None
    return Action(
        action_id=row["action_id"],
        workflow_id=row["workflow_id"],
        name=row["name"],
        stage=ExecutionStage(row["stage"]),
        idempotency_key=row["idempotency_key"],
        status=ActionStatus(row["status"]),
        attempts=row["attempts"],
        version=row["version"],
        result=result,
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class DurableWorkflowStore:
    """Transactional SQLite store for local Phase 8 workflow state.

    A new connection is opened per operation. WAL plus synchronous=FULL is used
    for the local single-host lab; this is not a multi-host HA coordination DB.
    """

    def __init__(self, database: Path | str, timeout_seconds: float = 10.0):
        self.database = Path(database).expanduser().resolve()
        self.timeout_seconds = timeout_seconds
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.database.parent.mkdir(parents=True, exist_ok=True)
        if self.database.exists() and self.database.is_dir():
            raise PersistenceError(f"database path is a directory: {self.database}")
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.database),
            timeout=self.timeout_seconds,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute(f"PRAGMA busy_timeout = {int(self.timeout_seconds * 1000)}")
        return conn

    def _initialize(self) -> None:
        conn = self._connect()
        try:
            mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise PersistenceError(f"SQLite refused WAL mode; active journal mode is {mode!r}")

            current_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if current_version > SCHEMA_VERSION:
                raise UnsupportedSchemaVersion(
                    f"database schema version {current_version} is newer than supported {SCHEMA_VERSION}"
                )
            if current_version == SCHEMA_VERSION:
                return

            conn.execute("BEGIN EXCLUSIVE")
            try:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS workflows (
                        workflow_id TEXT PRIMARY KEY,
                        workflow_type TEXT NOT NULL CHECK(workflow_type IN ('FAILOVER','FAILBACK')),
                        source_region TEXT NOT NULL CHECK(source_region IN ('A','B')),
                        target_region TEXT NOT NULL CHECK(target_region IN ('A','B')),
                        status TEXT NOT NULL,
                        stage TEXT NOT NULL,
                        approval_status TEXT NOT NULL,
                        approval_actor TEXT,
                        approval_reason TEXT,
                        reason TEXT,
                        version INTEGER NOT NULL CHECK(version >= 0),
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        CHECK(source_region <> target_region)
                    )"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS workflow_actions (
                        action_id TEXT PRIMARY KEY,
                        workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id) ON DELETE RESTRICT,
                        name TEXT NOT NULL,
                        stage TEXT NOT NULL,
                        idempotency_key TEXT NOT NULL UNIQUE,
                        status TEXT NOT NULL,
                        attempts INTEGER NOT NULL CHECK(attempts >= 0),
                        version INTEGER NOT NULL CHECK(version >= 0),
                        result_json TEXT,
                        error TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS workflow_events (
                        event_id TEXT PRIMARY KEY,
                        workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id) ON DELETE RESTRICT,
                        sequence INTEGER NOT NULL CHECK(sequence > 0),
                        aggregate_type TEXT NOT NULL CHECK(aggregate_type IN ('WORKFLOW','ACTION')),
                        aggregate_id TEXT NOT NULL,
                        event_type TEXT NOT NULL,
                        occurred_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        UNIQUE(workflow_id, sequence)
                    )"""
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_workflow_events_workflow_sequence "
                    "ON workflow_events(workflow_id, sequence)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_workflow_actions_workflow "
                    "ON workflow_actions(workflow_id)"
                )
                conn.execute(
                    """CREATE TRIGGER IF NOT EXISTS workflow_events_no_update
                       BEFORE UPDATE ON workflow_events
                       BEGIN SELECT RAISE(ABORT, 'workflow event journal is append-only'); END"""
                )
                conn.execute(
                    """CREATE TRIGGER IF NOT EXISTS workflow_events_no_delete
                       BEFORE DELETE ON workflow_events
                       BEGIN SELECT RAISE(ABORT, 'workflow event journal is append-only'); END"""
                )
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

    @staticmethod
    def _append_event(
        conn: sqlite3.Connection,
        workflow_id: str,
        aggregate_type: str,
        aggregate_id: str,
        event_type: str,
        payload: dict[str, Any],
        occurred_at: str | None = None,
    ) -> dict[str, Any]:
        if not event_type or not event_type.strip():
            raise PersistenceError("event_type must be non-empty")
        payload_json = _json_dumps(payload)
        sequence = int(
            conn.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM workflow_events WHERE workflow_id = ?",
                (workflow_id,),
            ).fetchone()[0]
        )
        event = {
            "event_id": str(uuid.uuid4()),
            "workflow_id": workflow_id,
            "sequence": sequence,
            "aggregate_type": aggregate_type,
            "aggregate_id": aggregate_id,
            "event_type": event_type,
            "occurred_at": occurred_at or utc_now(),
            "payload_json": payload_json,
        }
        conn.execute(
            """INSERT INTO workflow_events
               (event_id, workflow_id, sequence, aggregate_type, aggregate_id,
                event_type, occurred_at, payload_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event["event_id"], event["workflow_id"], event["sequence"],
                event["aggregate_type"], event["aggregate_id"], event["event_type"],
                event["occurred_at"], event["payload_json"],
            ),
        )
        return event

    @staticmethod
    def _workflow_values(workflow: Workflow) -> tuple[Any, ...]:
        return (
            workflow.workflow_type.value,
            workflow.source_region,
            workflow.target_region,
            workflow.status.value,
            workflow.stage.value,
            workflow.approval_status.value,
            workflow.approval_actor,
            workflow.approval_reason,
            workflow.reason,
            workflow.version,
            workflow.created_at,
            workflow.updated_at,
            workflow.workflow_id,
        )

    @staticmethod
    def _action_values(action: Action) -> tuple[Any, ...]:
        result_json = _json_dumps(action.result) if action.result is not None else None
        return (
            action.workflow_id,
            action.name,
            action.stage.value,
            action.idempotency_key,
            action.status.value,
            action.attempts,
            action.version,
            result_json,
            action.error,
            action.created_at,
            action.updated_at,
            action.action_id,
        )

    def create_workflow(self, workflow: Workflow) -> Workflow:
        if not isinstance(workflow, Workflow):
            raise TypeError("workflow must be a Workflow instance")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO workflows
                   (workflow_id, workflow_type, source_region, target_region, status,
                    stage, approval_status, approval_actor, approval_reason, reason,
                    version, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    workflow.workflow_id, workflow.workflow_type.value,
                    workflow.source_region, workflow.target_region, workflow.status.value,
                    workflow.stage.value, workflow.approval_status.value,
                    workflow.approval_actor, workflow.approval_reason, workflow.reason,
                    workflow.version, workflow.created_at, workflow.updated_at,
                ),
            )
            self._append_event(
                conn, workflow.workflow_id, "WORKFLOW", workflow.workflow_id,
                "WORKFLOW_CREATED", workflow.to_dict(), workflow.created_at,
            )
            conn.commit()
            return workflow
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise PersistenceError(f"cannot create workflow {workflow.workflow_id}: {exc}") from exc
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def load_workflow(self, workflow_id: str) -> Workflow:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM workflows WHERE workflow_id = ?", (workflow_id,)).fetchone()
            if row is None:
                raise WorkflowNotFound(workflow_id)
            return _workflow_from_row(row)
        finally:
            conn.close()

    def save_workflow(
        self,
        workflow: Workflow,
        *,
        expected_version: int,
        event_type: str,
        payload: dict[str, Any] | None = None,
    ) -> Workflow:
        if workflow.version != expected_version + 1:
            raise PersistenceError(
                f"workflow version must advance exactly once: expected {expected_version + 1}, got {workflow.version}"
            )
        event_payload = payload if payload is not None else workflow.to_dict()
        # Validate payload before opening the transaction or updating the row.
        _json_dumps(event_payload)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?", (workflow.workflow_id,)
            ).fetchone()
            if current is None:
                raise WorkflowNotFound(workflow.workflow_id)
            immutable = ("workflow_type", "source_region", "target_region", "created_at")
            proposed = workflow.to_dict()
            for column in immutable:
                if str(proposed[column]).lower() != str(current[column]).lower():
                    raise PersistenceError(f"workflow identity field {column} is immutable")
            cursor = conn.execute(
                """UPDATE workflows SET
                    status=?, stage=?, approval_status=?, approval_actor=?, approval_reason=?,
                    reason=?, version=?, updated_at=?
                   WHERE workflow_id=? AND version=?""",
                (
                    workflow.status.value, workflow.stage.value, workflow.approval_status.value,
                    workflow.approval_actor, workflow.approval_reason, workflow.reason,
                    workflow.version, workflow.updated_at, workflow.workflow_id, expected_version,
                ),
            )
            if cursor.rowcount != 1:
                actual = conn.execute(
                    "SELECT version FROM workflows WHERE workflow_id = ?", (workflow.workflow_id,)
                ).fetchone()
                actual_version = actual["version"] if actual else "missing"
                raise VersionConflict(
                    f"stale workflow version: expected {expected_version}, current version is {actual_version}"
                )
            self._append_event(
                conn, workflow.workflow_id, "WORKFLOW", workflow.workflow_id,
                event_type, event_payload, workflow.updated_at,
            )
            conn.commit()
            return workflow
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_action(self, action: Action) -> Action:
        if not isinstance(action, Action):
            raise TypeError("action must be an Action instance")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO workflow_actions
                   (action_id, workflow_id, name, stage, idempotency_key, status,
                    attempts, version, result_json, error, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    action.action_id, action.workflow_id, action.name, action.stage.value,
                    action.idempotency_key, action.status.value, action.attempts,
                    action.version, _json_dumps(action.result) if action.result is not None else None,
                    action.error, action.created_at, action.updated_at,
                ),
            )
            self._append_event(
                conn, action.workflow_id, "ACTION", action.action_id,
                "ACTION_CREATED", action.to_dict(), action.created_at,
            )
            conn.commit()
            return action
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            if "idempotency_key" in str(exc).lower():
                raise IdempotencyConflict(
                    f"idempotency key is already registered: {action.idempotency_key}"
                ) from exc
            raise PersistenceError(f"cannot create action {action.action_id}: {exc}") from exc
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def load_action(self, action_id: str) -> Action:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM workflow_actions WHERE action_id = ?", (action_id,)
            ).fetchone()
            if row is None:
                raise ActionNotFound(action_id)
            return _action_from_row(row)
        finally:
            conn.close()

    def find_action_by_idempotency_key(self, idempotency_key: str) -> Action | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM workflow_actions WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            return _action_from_row(row) if row is not None else None
        finally:
            conn.close()

    def save_action(
        self,
        action: Action,
        *,
        expected_version: int,
        event_type: str,
        payload: dict[str, Any] | None = None,
    ) -> Action:
        if action.version != expected_version + 1:
            raise PersistenceError(
                f"action version must advance exactly once: expected {expected_version + 1}, got {action.version}"
            )
        event_payload = payload if payload is not None else action.to_dict()
        _json_dumps(event_payload)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT * FROM workflow_actions WHERE action_id = ?", (action.action_id,)
            ).fetchone()
            if current is None:
                raise ActionNotFound(action.action_id)
            immutable = ("workflow_id", "name", "stage", "idempotency_key", "created_at")
            proposed = action.to_dict()
            for column in immutable:
                if str(proposed[column]).lower() != str(current[column]).lower():
                    raise PersistenceError(f"action identity field {column} is immutable")
            cursor = conn.execute(
                """UPDATE workflow_actions SET
                    status=?, attempts=?, version=?, result_json=?, error=?, updated_at=?
                   WHERE action_id=? AND version=?""",
                (
                    action.status.value, action.attempts, action.version,
                    _json_dumps(action.result) if action.result is not None else None,
                    action.error, action.updated_at, action.action_id, expected_version,
                ),
            )
            if cursor.rowcount != 1:
                actual = conn.execute(
                    "SELECT version FROM workflow_actions WHERE action_id = ?", (action.action_id,)
                ).fetchone()
                actual_version = actual["version"] if actual else "missing"
                raise VersionConflict(
                    f"stale action version: expected {expected_version}, current version is {actual_version}"
                )
            self._append_event(
                conn, action.workflow_id, "ACTION", action.action_id,
                event_type, event_payload, action.updated_at,
            )
            conn.commit()
            return action
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_events(self, workflow_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        if after_sequence < 0:
            raise ValueError("after_sequence must be non-negative")
        conn = self._connect()
        try:
            rows = conn.execute(
                """SELECT event_id, workflow_id, sequence, aggregate_type, aggregate_id,
                          event_type, occurred_at, payload_json
                   FROM workflow_events
                   WHERE workflow_id = ? AND sequence > ?
                   ORDER BY sequence""",
                (workflow_id, after_sequence),
            ).fetchall()
            return [
                {
                    "event_id": row["event_id"],
                    "workflow_id": row["workflow_id"],
                    "sequence": row["sequence"],
                    "aggregate_type": row["aggregate_type"],
                    "aggregate_id": row["aggregate_id"],
                    "event_type": row["event_type"],
                    "occurred_at": row["occurred_at"],
                    "payload": json.loads(row["payload_json"]),
                }
                for row in rows
            ]
        finally:
            conn.close()

    def append_event(self, workflow_id: str, aggregate_type: str, aggregate_id: str,
                     event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Append an immutable evidence/audit event without changing aggregate state."""
        _json_dumps(payload)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT 1 FROM workflows WHERE workflow_id = ?", (workflow_id,)).fetchone()
            if exists is None:
                raise WorkflowNotFound(workflow_id)
            occurred_at = utc_now()
            event = self._append_event(conn, workflow_id, aggregate_type, aggregate_id,
                                       event_type, payload, occurred_at)
            conn.commit()
            return event
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def integrity_check(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            result = [row[0] for row in conn.execute("PRAGMA integrity_check").fetchall()]
            foreign_key_errors = [tuple(row) for row in conn.execute("PRAGMA foreign_key_check").fetchall()]
            return {
                "ok": result == ["ok"] and not foreign_key_errors,
                "integrity_check": result,
                "foreign_key_errors": foreign_key_errors,
                "schema_version": int(conn.execute("PRAGMA user_version").fetchone()[0]),
                "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
            }
        finally:
            conn.close()

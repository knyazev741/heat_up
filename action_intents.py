"""Durable Episode and ActionIntent persistence; no external calls."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from database import get_db_connection

TERMINAL_ACTION_STATES = {"SUCCEEDED", "FAILED", "YIELDED"}


@dataclass(frozen=True)
class ActionAdmission:
    allowed: bool
    request_id: str
    result: dict[str, Any]
    success: bool


def _now() -> str:
    return datetime.utcnow().isoformat()


def init_action_tables() -> None:
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS warmup_episodes (
                episode_uuid TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL,
                state TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                plan_hash TEXT NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                completed_at DATETIME
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_warmup_episode_running
            ON warmup_episodes(account_id, state, created_at)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS action_intents (
                request_id TEXT PRIMARY KEY,
                episode_uuid TEXT NOT NULL,
                account_id INTEGER NOT NULL,
                action_index INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                action_json TEXT NOT NULL,
                state TEXT NOT NULL,
                result_json TEXT,
                task_error_json TEXT,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                submitted_at DATETIME,
                completed_at DATETIME,
                UNIQUE(episode_uuid, action_index)
            )
            """
        )


def begin_episode(
    account_id: int, actions: list[dict[str, Any]]
) -> tuple[str, list[dict[str, Any]]]:
    """Persist the plan before execution and resume the running plan after restart."""
    init_action_tables()
    plan_json = json.dumps(actions, ensure_ascii=False, sort_keys=True)
    plan_hash = hashlib.sha256(plan_json.encode()).hexdigest()
    with get_db_connection() as conn:
        running = conn.execute(
            """
            SELECT episode_uuid, plan_json FROM warmup_episodes
            WHERE account_id = ? AND state = 'RUNNING'
            ORDER BY created_at DESC LIMIT 1
            """,
            (account_id,),
        ).fetchone()
        if running:
            return running["episode_uuid"], json.loads(running["plan_json"])

        episode_uuid = uuid.uuid4().hex
        now = _now()
        conn.execute(
            """
            INSERT INTO warmup_episodes (
                episode_uuid, account_id, state, plan_json, plan_hash, created_at, updated_at
            ) VALUES (?, ?, 'RUNNING', ?, ?, ?, ?)
            """,
            (episode_uuid, account_id, plan_json, plan_hash, now, now),
        )
    return episode_uuid, actions


def _stored_admission(row: sqlite3.Row) -> ActionAdmission:
    result = json.loads(row["result_json"]) if row["result_json"] else {}
    if row["state"] == "SUCCEEDED":
        return ActionAdmission(False, row["request_id"], result, True)
    if row["state"] in {"SUBMITTED", "UNKNOWN"}:
        result = result or {"error": "action_outcome_unknown", "unknown": True}
        return ActionAdmission(False, row["request_id"], result, False)
    if row["state"] in TERMINAL_ACTION_STATES:
        result = result or json.loads(row["task_error_json"] or "{}")
        return ActionAdmission(False, row["request_id"], result, False)
    raise RuntimeError(f"invalid_action_state:{row['state']}")


def reserve_action(
    episode_uuid: str,
    account_id: int,
    action_index: int,
    action: dict[str, Any],
) -> ActionAdmission:
    """Reserve once per stable request ID; never blindly retry submitted work."""
    init_action_tables()
    request_id = f"{episode_uuid}:{action_index}"
    action_type = str(action.get("action") or "unknown")
    action_json = json.dumps(action, ensure_ascii=False, sort_keys=True)
    with get_db_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM action_intents WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if existing:
            if existing["state"] == "RESERVED":
                return ActionAdmission(True, request_id, {}, False)
            return _stored_admission(existing)

        now = _now()
        conn.execute(
            """
            INSERT INTO action_intents (
                request_id, episode_uuid, account_id, action_index, action_type,
                action_json, state, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'RESERVED', ?, ?)
            """,
            (
                request_id,
                episode_uuid,
                account_id,
                action_index,
                action_type,
                action_json,
                now,
                now,
            ),
        )
    return ActionAdmission(True, request_id, {}, False)


def mark_action_submitted(request_id: str) -> bool:
    """Transition RESERVED to SUBMITTED exactly once immediately before RPC."""
    now = _now()
    with get_db_connection() as conn:
        changed = conn.execute(
            """
            UPDATE action_intents
            SET state = 'SUBMITTED', submitted_at = ?, updated_at = ?
            WHERE request_id = ? AND state = 'RESERVED'
            """,
            (now, now, request_id),
        ).rowcount
    return changed == 1


def complete_action(
    request_id: str,
    *,
    outcome: str,
    result: dict[str, Any] | None = None,
    task_error: dict[str, Any] | None = None,
) -> None:
    """Persist a terminal result or UNKNOWN; matching ID is always required."""
    if outcome not in {"SUCCEEDED", "FAILED", "UNKNOWN", "YIELDED"}:
        raise ValueError("invalid_action_outcome")
    state = outcome
    now = _now()
    with get_db_connection() as conn:
        conn.execute(
            """
            UPDATE action_intents
            SET state = ?, result_json = ?, task_error_json = ?, completed_at = ?, updated_at = ?
            WHERE request_id = ? AND state IN ('RESERVED', 'SUBMITTED', 'UNKNOWN')
            """,
            (
                state,
                json.dumps(result, ensure_ascii=False) if result is not None else None,
                json.dumps(task_error, ensure_ascii=False)
                if task_error is not None
                else None,
                now,
                now,
                request_id,
            ),
        )


def finish_episode(episode_uuid: str) -> None:
    """Complete the plan, preserving UNKNOWN if any intent needs reconciliation."""
    with get_db_connection() as conn:
        unknown = conn.execute(
            """
            SELECT COUNT(*) AS count FROM action_intents
            WHERE episode_uuid = ? AND state IN ('SUBMITTED', 'UNKNOWN')
            """,
            (episode_uuid,),
        ).fetchone()["count"]
        state = "UNKNOWN" if unknown else "COMPLETED"
        conn.execute(
            """
            UPDATE warmup_episodes SET state = ?, updated_at = ?, completed_at = ?
            WHERE episode_uuid = ? AND state = 'RUNNING'
            """,
            (state, _now(), _now(), episode_uuid),
        )

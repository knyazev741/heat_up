"""Durable continuous warmup programs and explicit work assignments.

This module owns only SQLite state. It performs no Telegram or HTTP calls.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from database import get_db_connection

ACTIVE_WORK_STATES = ("ACTIVE", "ATTACHING", "DRAINING")
VALID_COEXISTENCE_POLICIES = {"EXCLUSIVE", "PASSIVE_SHARED"}


class WorkConflictError(RuntimeError):
    """A different active work assignment owns the account."""


@dataclass(frozen=True)
class WorkDecision:
    allowed: bool
    passive_only: bool
    reason: str


def _now() -> str:
    return datetime.utcnow().isoformat()


def init_work_tables() -> None:
    """Create additive continuous-program and work-assignment tables."""
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS warmup_programs (
                account_id INTEGER PRIMARY KEY,
                state TEXT NOT NULL DEFAULT 'WARMING',
                work_fence INTEGER NOT NULL DEFAULT 0,
                program_revision INTEGER NOT NULL DEFAULT 1,
                state_version INTEGER NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS work_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                work_id TEXT NOT NULL,
                work_type TEXT NOT NULL,
                work_revision INTEGER NOT NULL,
                coexistence_policy TEXT NOT NULL DEFAULT 'EXCLUSIVE',
                priority INTEGER NOT NULL DEFAULT 100,
                state TEXT NOT NULL DEFAULT 'ACTIVE',
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                completed_at DATETIME,
                UNIQUE(account_id, work_id, work_revision)
            )
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_work_active_account
            ON work_assignments(account_id) WHERE state IN ('ACTIVE', 'ATTACHING', 'DRAINING')
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_work_account_history
            ON work_assignments(account_id, work_revision DESC)
            """
        )


def ensure_warmup_program(account_id: int) -> dict[str, Any]:
    """Enroll once and return a continuous program; never finish it on detach."""
    init_work_tables()
    now = _now()
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO warmup_programs (
                account_id, state, work_fence, program_revision, state_version, created_at, updated_at
            ) VALUES (?, 'WARMING', 0, 1, 1, ?, ?)
            """,
            (account_id, now, now),
        )
        row = conn.execute(
            "SELECT * FROM warmup_programs WHERE account_id = ?",
            (account_id,),
        ).fetchone()
    if row is None:
        raise RuntimeError(f"warmup_program_missing:{account_id}")
    return dict(row)


def get_active_work(account_id: int) -> dict[str, Any] | None:
    init_work_tables()
    with get_db_connection() as conn:
        row = conn.execute(
            """
            SELECT * FROM work_assignments
            WHERE account_id = ? AND state IN ('ACTIVE', 'ATTACHING', 'DRAINING')
            ORDER BY work_revision DESC LIMIT 1
            """,
            (account_id,),
        ).fetchone()
    return dict(row) if row else None


def attach_work(
    account_id: int,
    work_id: str,
    *,
    work_type: str = "ORDER",
    coexistence_policy: str = "EXCLUSIVE",
    priority: int = 100,
) -> dict[str, Any]:
    """Attach idempotently or fail without changing the current assignment."""
    if not work_id:
        raise ValueError("work_id_required")
    coexistence_policy = coexistence_policy.upper()
    if coexistence_policy not in VALID_COEXISTENCE_POLICIES:
        raise ValueError("invalid_coexistence_policy")

    existing = get_active_work(account_id)
    if existing:
        if (
            existing["work_id"] == work_id
            and existing["work_type"] == work_type
            and existing["coexistence_policy"] == coexistence_policy
        ):
            return existing
        raise WorkConflictError(f"work_assignment_active:{existing['work_id']}")

    program = ensure_warmup_program(account_id)
    revision = int(program["work_fence"]) + 1
    now = _now()
    try:
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT INTO work_assignments (
                    account_id, work_id, work_type, work_revision, coexistence_policy,
                    priority, state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
                """,
                (
                    account_id,
                    work_id,
                    work_type,
                    revision,
                    coexistence_policy,
                    priority,
                    now,
                    now,
                ),
            )
            changed = conn.execute(
                """
                UPDATE warmup_programs
                SET work_fence = ?, state_version = state_version + 1, updated_at = ?
                WHERE account_id = ? AND work_fence = ? AND state_version = ?
                """,
                (
                    revision,
                    now,
                    account_id,
                    program["work_fence"],
                    program["state_version"],
                ),
            ).rowcount
            if changed != 1:
                raise WorkConflictError(f"program_revision_conflict:{account_id}")
    except sqlite3.IntegrityError as exc:
        raise WorkConflictError(f"work_assignment_active:{account_id}") from exc

    active = get_active_work(account_id)
    if active is None:
        raise RuntimeError("work_assignment_not_persisted")
    return active


def detach_work(account_id: int, work_id: str) -> bool:
    """Detach only matching work; preserve the continuous program and history."""
    active = get_active_work(account_id)
    if active is None or active["work_id"] != work_id:
        return False
    now = _now()
    with get_db_connection() as conn:
        conn.execute(
            """
            UPDATE work_assignments
            SET state = 'DETACHED', updated_at = ?, completed_at = ?
            WHERE id = ? AND state IN ('ACTIVE', 'ATTACHING', 'DRAINING')
            """,
            (now, now, active["id"]),
        )
        conn.execute(
            """
            UPDATE warmup_programs
            SET state_version = state_version + 1, updated_at = ?
            WHERE account_id = ?
            """,
            (now, account_id),
        )
    return True


def reconcile_order_activity(
    account_id: int,
    *,
    order_active: bool,
    coexistence_policy: str = "EXCLUSIVE",
    passive_shared_enabled: bool = False,
) -> WorkDecision:
    """Apply current order status without completing the warmup program."""
    work_id = f"order:{account_id}"
    coexistence_policy = coexistence_policy.upper()
    ensure_warmup_program(account_id)
    if not order_active:
        detach_work(account_id, work_id)
        return WorkDecision(allowed=True, passive_only=False, reason="no_active_order")

    attach_work(
        account_id,
        work_id,
        work_type="ORDER",
        coexistence_policy=coexistence_policy,
        priority=100,
    )
    if coexistence_policy == "EXCLUSIVE":
        return WorkDecision(
            allowed=False, passive_only=False, reason="exclusive_work_active"
        )
    if not passive_shared_enabled:
        return WorkDecision(
            allowed=False, passive_only=False, reason="passive_shared_disabled"
        )
    return WorkDecision(
        allowed=True, passive_only=True, reason="passive_shared_enabled"
    )

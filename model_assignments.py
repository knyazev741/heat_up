"""Persistent, independent planner and human-writer model assignments."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from config import settings
from database import get_db_connection

VALID_MODEL_ROLES = {"PLANNER", "WRITER"}


class ModelAssignmentConflictError(RuntimeError):
    """The assignment changed concurrently or has incompatible identity."""


def init_model_assignment_tables() -> None:
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS warmup_model_assignments (
                account_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                model TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 1,
                updated_at DATETIME NOT NULL,
                PRIMARY KEY (account_id, role)
            )
            """
        )


def _default_model(role: str) -> str:
    return (
        settings.warmup_planner_model
        if role == "PLANNER"
        else settings.warmup_writer_model
    )


def resolve_model(account_id: int | None, role: str) -> str:
    """Resolve one role independently; persist the first effective assignment."""
    role = role.upper()
    if role not in VALID_MODEL_ROLES:
        raise ValueError("invalid_model_role")
    default = _default_model(role)
    if account_id is None:
        return default

    init_model_assignment_tables()
    now = datetime.utcnow().isoformat()
    with get_db_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO warmup_model_assignments (account_id, role, model, revision, updated_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (account_id, role, default, now),
        )
        row = conn.execute(
            "SELECT model FROM warmup_model_assignments WHERE account_id = ? AND role = ?",
            (account_id, role),
        ).fetchone()
    return row["model"] if row else default


def assign_model(
    account_id: int,
    role: str,
    model: str,
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Persist an independent assignment with optional CAS revision checking."""
    role = role.upper()
    if role not in VALID_MODEL_ROLES:
        raise ValueError("invalid_model_role")
    if not model.strip():
        raise ValueError("model_required")

    init_model_assignment_tables()
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT revision FROM warmup_model_assignments WHERE account_id = ? AND role = ?",
            (account_id, role),
        ).fetchone()
        current_revision = row["revision"] if row else 0
        if expected_revision is not None and expected_revision != current_revision:
            raise ModelAssignmentConflictError(
                f"model_assignment_revision:{account_id}:{role}:{current_revision}"
            )

        next_revision = current_revision + 1
        now = datetime.utcnow().isoformat()
        conn.execute(
            """
            INSERT INTO warmup_model_assignments (account_id, role, model, revision, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(account_id, role) DO UPDATE SET
                model = excluded.model,
                revision = excluded.revision,
                updated_at = excluded.updated_at
            """,
            (account_id, role, model.strip(), next_revision, now),
        )
    return {
        "account_id": account_id,
        "role": role,
        "model": model.strip(),
        "revision": next_revision,
        "updated_at": now,
    }

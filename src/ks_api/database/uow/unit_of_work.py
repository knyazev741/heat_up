"""SQLite transaction context shared by warmup repositories."""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from contextvars import ContextVar

import database

_CONNECTION: ContextVar[sqlite3.Connection | None] = ContextVar("warmup_sqlite_uow", default=None)


def current_connection() -> sqlite3.Connection | None:
    return _CONNECTION.get()


@asynccontextmanager
async def unit_of_work():
    """Commit once at the outermost transaction boundary; nested calls share it."""
    existing = _CONNECTION.get()
    if existing is not None:
        yield existing
        return

    conn = sqlite3.connect(database.DATABASE_PATH)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row
    token = _CONNECTION.set(conn)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _CONNECTION.reset(token)
        conn.close()

"""Durable SQLite state store for the single-account work coordinator."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from database import get_db_connection
from ks_core.schema.warmup import WorkType
from ks_dispatcher.warmup.coordinator import AccountWorkCoordinator, WorkAdmissionError, _AccountRuntime, _PlannedAction
from ks_core.schema.warmup import WorkMode


def init_coordinator_schema() -> None:
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS warmup_coordinator_state (
                account_id INTEGER PRIMARY KEY,
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        try:
            conn.execute("ALTER TABLE warmup_coordinator_state ADD COLUMN version INTEGER")
            conn.execute("UPDATE warmup_coordinator_state SET version = 0 WHERE version IS NULL")
        except Exception:
            pass


class DurableAccountWorkCoordinator(AccountWorkCoordinator):
    """AccountWorkCoordinator with restart-safe per-account snapshots."""

    def __init__(self) -> None:
        super().__init__()
        init_coordinator_schema()

    def _account(self, account_id: int) -> _AccountRuntime:
        if account_id not in self._accounts:
            with get_db_connection() as conn:
                row = conn.execute(
                    "SELECT data FROM warmup_coordinator_state WHERE account_id = ?",
                    (account_id,),
                ).fetchone()
            if row:
                data = json.loads(row["data"])
                self._accounts[account_id] = _AccountRuntime(
                    work_mode=WorkMode(data["work_mode"]),
                    work_type=WorkType(data["work_type"]),
                    work_id=data.get("work_id"),
                    work_fence=data["work_fence"],
                    work_pending=data["work_pending"],
                    pending_request_id=data.get("pending_request_id"),
                    running_origin=data.get("running_origin"),
                    running_request_id=data.get("running_request_id"),
                    snapshot_epoch=data["snapshot_epoch"],
                    terminal=data["terminal"],
                    planned={
                        key: _PlannedAction(**value)
                        for key, value in data.get("planned", {}).items()
                    },
                    used_request_ids=set(data.get("used_request_ids", [])),
                    yielded_request_ids=set(data.get("yielded_request_ids", [])),
                )
            else:
                self._accounts[account_id] = _AccountRuntime()
        account = self._accounts[account_id]
        if account.running_origin is not None:
            lease = getattr(account, "running_lease_expires_at", None)
            if lease is None or lease <= datetime.now(UTC):
                account.running_origin = None
                account.running_request_id = None
        return account

    def _persist(self, account_id: int) -> None:
        account = self._accounts[account_id]
        data: dict[str, Any] = {
            "work_mode": account.work_mode.value,
            "work_type": account.work_type.value,
            "work_id": account.work_id,
            "work_fence": account.work_fence,
            "work_pending": account.work_pending,
            "pending_request_id": account.pending_request_id,
            "running_origin": account.running_origin,
            "running_request_id": account.running_request_id,
            "snapshot_epoch": account.snapshot_epoch,
            "terminal": account.terminal,
            "planned": {
                key: {
                    "request_id": value.request_id,
                    "action_class": value.action_class.value,
                    "work_fence": value.work_fence,
                    "snapshot_epoch": value.snapshot_epoch,
                }
                for key, value in account.planned.items()
            },
            "used_request_ids": sorted(account.used_request_ids),
            "yielded_request_ids": sorted(account.yielded_request_ids),
            "running_lease_expires_at": (
                getattr(account, "running_lease_expires_at", None).isoformat()
                if getattr(account, "running_lease_expires_at", None)
                else None
            ),
        }
        with get_db_connection() as conn:
            current = conn.execute(
                "SELECT version FROM warmup_coordinator_state WHERE account_id = ?",
                (account_id,),
            ).fetchone()
            current_version = current["version"] if current else 0
            data["version"] = current_version + 1
            changed = conn.execute(
                """
                INSERT INTO warmup_coordinator_state (account_id, data, updated_at, version)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    data = excluded.data, updated_at = excluded.updated_at, version = excluded.version
                WHERE warmup_coordinator_state.version = ?
                """,
                (account_id, json.dumps(data, ensure_ascii=False), datetime.now(UTC).isoformat(), current_version + 1, current_version),
            ).rowcount
        if changed != 1:
            raise WorkAdmissionError("coordinator_state_conflict")

    async def attach(self, **kwargs) -> None:
        try:
            return await super().attach(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

    async def detach(self, **kwargs) -> None:
        try:
            return await super().detach(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

    async def mark_work_pending(self, **kwargs) -> None:
        try:
            return await super().mark_work_pending(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

    async def yield_work_pending(self, **kwargs) -> None:
        try:
            return await super().yield_work_pending(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

    async def admit_work(self, **kwargs):
        try:
            permit = await super().admit_work(**kwargs)
            account = self._account(kwargs["account_id"])
            account.running_lease_expires_at = datetime.now(UTC) + timedelta(minutes=15)
            return permit
        finally:
            self._persist(kwargs["account_id"])

    async def plan_background(self, **kwargs) -> None:
        try:
            return await super().plan_background(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

    async def admit_background(self, **kwargs):
        try:
            permit = await super().admit_background(**kwargs)
            account = self._account(kwargs["account_id"])
            account.running_lease_expires_at = datetime.now(UTC) + timedelta(minutes=15)
            return permit
        finally:
            self._persist(kwargs["account_id"])

    async def yield_permit(self, permit) -> None:
        try:
            return await super().yield_permit(permit)
        finally:
            self._persist(permit.account_id)

    async def complete_permit(self, permit) -> None:
        try:
            return await super().complete_permit(permit)
        finally:
            self._persist(permit.account_id)

    async def refresh_background(self, **kwargs):
        try:
            return await super().refresh_background(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

    async def mark_terminal(self, **kwargs) -> None:
        try:
            return await super().mark_terminal(**kwargs)
        finally:
            self._persist(kwargs["account_id"])

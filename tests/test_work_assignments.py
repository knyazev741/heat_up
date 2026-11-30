"""Offline durable Program and WorkAssignment regressions."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

import database
import scheduler as scheduler_module
from config import settings
from work import (
    WorkConflictError,
    attach_work,
    ensure_warmup_program,
    get_active_work,
    reconcile_order_activity,
)


def _init_db(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()


def test_program_continues_after_order_detach(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 201
    assert ensure_warmup_program(account_id)["state"] == "WARMING"

    blocked = reconcile_order_activity(account_id, order_active=True)
    assert blocked.allowed is False
    assert blocked.reason == "exclusive_work_active"

    resumed = reconcile_order_activity(account_id, order_active=False)
    assert resumed.allowed is True
    assert get_active_work(account_id) is None
    assert ensure_warmup_program(account_id)["state"] == "WARMING"


def test_passive_shared_requires_explicit_opt_in(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 202

    disabled = reconcile_order_activity(
        account_id,
        order_active=True,
        coexistence_policy="PASSIVE_SHARED",
        passive_shared_enabled=False,
    )
    assert disabled.allowed is False
    assert disabled.reason == "passive_shared_disabled"

    enabled = reconcile_order_activity(
        account_id,
        order_active=True,
        coexistence_policy="PASSIVE_SHARED",
        passive_shared_enabled=True,
    )
    assert enabled.allowed is True
    assert enabled.passive_only is True


def test_conflicting_attach_has_no_side_effects(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 203
    original = attach_work(account_id, "order:203")
    version = ensure_warmup_program(account_id)["state_version"]

    with pytest.raises(WorkConflictError):
        attach_work(account_id, "maintenance:other")

    assert get_active_work(account_id)["id"] == original["id"]
    assert ensure_warmup_program(account_id)["state_version"] == version


def test_future_work_type_defaults_to_exclusive(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 204
    work = attach_work(account_id, "maintenance:204", work_type="MAINTENANCE")
    assert work["coexistence_policy"] == "EXCLUSIVE"
    assert work["work_revision"] == 1


def test_scheduler_rejects_exclusive_work_before_side_effects(
    tmp_path, monkeypatch
) -> None:
    _init_db(tmp_path, monkeypatch)
    with database.get_db_connection() as conn:
        account_id = conn.execute(
            "INSERT INTO accounts (session_id, phone_number, warmup_stage) VALUES (?, ?, 1)",
            ("205", "test"),
        ).lastrowid

    monkeypatch.setattr(
        scheduler_module,
        "verify_account_status_via_api",
        AsyncMock(return_value={"passive_only": True, "reason": "order_active"}),
    )
    update_account = Mock()
    monkeypatch.setattr(scheduler_module, "update_account", update_account)
    scheduler = scheduler_module.WarmupScheduler()
    scheduler.action_planner.generate_action_plan = AsyncMock(
        side_effect=AssertionError("planner must not run for exclusive work")
    )

    asyncio.run(scheduler.warmup_account(account_id))

    update_account.assert_not_called()
    scheduler.action_planner.generate_action_plan.assert_not_called()
    assert get_active_work(account_id)["coexistence_policy"] == "EXCLUSIVE"


def test_healthy_pilot_account_stays_in_passive_mode(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    with database.get_db_connection() as conn:
        account_id = conn.execute(
            "INSERT INTO accounts (session_id, phone_number, warmup_stage) VALUES (?, ?, 1)",
            ("healthy-pilot", "test"),
        ).lastrowid
        conn.execute(
            "INSERT INTO personas (account_id, generated_name) VALUES (?, ?)",
            (account_id, "Test"),
        )

    monkeypatch.setattr(settings, "warmup_pilot_account_ids", str(account_id))
    monkeypatch.setattr(
        scheduler_module,
        "verify_account_status_via_api",
        AsyncMock(return_value=None),
    )
    scheduler = scheduler_module.WarmupScheduler()
    scheduler.action_planner.generate_action_plan = AsyncMock(return_value=[])
    scheduler.executor.execute_action_plan = AsyncMock(
        return_value={"successful_actions": 0, "failed_actions": 0}
    )

    asyncio.run(scheduler.warmup_account(account_id))

    assert (
        scheduler.executor.execute_action_plan.call_args.kwargs["passive_only"] is True
    )

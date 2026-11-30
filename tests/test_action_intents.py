"""Offline durable Episode/ActionIntent restart regressions."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

import database
import executor as executor_module
from action_intents import (
    begin_episode,
    complete_action,
    finish_episode,
    mark_action_submitted,
    reserve_action,
)


def _init_db(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()


def test_succeeded_action_is_replayed_without_second_rpc(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 401
    actions = [{"action": "read_messages", "channel_username": "@offline"}]
    episode_uuid, _ = begin_episode(account_id, actions)
    admission = reserve_action(episode_uuid, account_id, 1, actions[0])
    assert admission.allowed is True
    assert mark_action_submitted(admission.request_id) is True
    complete_action(
        admission.request_id, outcome="SUCCEEDED", result={"status": "read"}
    )
    finish_episode(episode_uuid)

    replay = reserve_action(episode_uuid, account_id, 1, actions[0])
    assert replay.allowed is False
    assert replay.success is True
    assert replay.result == {"status": "read"}


def test_submitted_action_is_unknown_and_not_retried(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 402
    actions = [{"action": "react_to_message", "message_id": 99}]
    episode_uuid, _ = begin_episode(account_id, actions)
    admission = reserve_action(episode_uuid, account_id, 1, actions[0])
    assert mark_action_submitted(admission.request_id) is True

    replayed_uuid, _ = begin_episode(account_id, actions)
    replay = reserve_action(replayed_uuid, account_id, 1, actions[0])
    assert replay.allowed is False
    assert replay.success is False
    assert replay.result["unknown"] is True


def test_reserved_action_can_resume_once_before_submit(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 403
    actions = [{"action": "idle", "duration_seconds": 0}]
    episode_uuid, _ = begin_episode(account_id, actions)
    first = reserve_action(episode_uuid, account_id, 1, actions[0])
    resumed = reserve_action(episode_uuid, account_id, 1, actions[0])
    assert first.allowed is True
    assert resumed.allowed is True
    assert resumed.request_id == first.request_id
    assert mark_action_submitted(resumed.request_id) is True
    assert mark_action_submitted(resumed.request_id) is False


def test_failed_action_is_not_retried(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 404
    actions = [{"action": "unknown_action"}]
    episode_uuid, _ = begin_episode(account_id, actions)
    admission = reserve_action(episode_uuid, account_id, 1, actions[0])
    assert mark_action_submitted(admission.request_id) is True
    complete_action(
        admission.request_id, outcome="FAILED", task_error={"message": "known failure"}
    )

    replay = reserve_action(episode_uuid, account_id, 1, actions[0])
    assert replay.allowed is False
    assert replay.result == {"message": "known failure"}


def test_executor_replays_after_crash_without_duplicate_rpc(
    tmp_path, monkeypatch
) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 405
    actions = [{"action": "read_messages", "channel_username": "@offline"}]
    executor = executor_module.ActionExecutor(object())
    executor._execute_single_action = AsyncMock(return_value={"status": "read"})
    monkeypatch.setattr(
        executor_module,
        "finish_episode",
        Mock(side_effect=[RuntimeError("crash_after_rpc"), None]),
    )

    with pytest.raises(RuntimeError, match="crash_after_rpc"):
        asyncio.run(
            executor.execute_action_plan(
                "offline-session", actions, account_id=account_id
            )
        )

    summary = asyncio.run(
        executor.execute_action_plan("offline-session", actions, account_id=account_id)
    )

    assert summary["successful_actions"] == 1
    assert executor._execute_single_action.call_count == 1


def test_resumed_plan_cannot_execute_forbidden_actions(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 406
    stored_actions = [
        {"action": "join_channel", "channel_username": "@forbidden"},
        {"action": "read_messages", "channel_username": "@offline"},
    ]
    begin_episode(account_id, stored_actions)

    executor = executor_module.ActionExecutor(object())
    executor._execute_single_action = AsyncMock(return_value={"status": "read"})
    summary = asyncio.run(
        executor.execute_action_plan(
            "offline-session",
            [{"action": "read_messages", "channel_username": "@offline"}],
            account_id=account_id,
            passive_only=True,
        )
    )

    assert summary["successful_actions"] == 2
    executor._execute_single_action.assert_called_once()
    assert (
        executor._execute_single_action.call_args.args[1]["action"] == "read_messages"
    )
    assert summary["results"][0]["result"]["status"] == "skipped_passive"

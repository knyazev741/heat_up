"""Offline production-safety regressions for HitUp warmup."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

import database
import executor as executor_module
import main as main_module
from config import settings
from scheduler import WarmupScheduler


def test_social_features_fail_closed_by_default() -> None:
    assert settings.scheduler_enabled is False
    assert settings.warmup_private_conversations_enabled is False
    assert settings.warmup_group_chats_enabled is False
    assert settings.warmup_real_chat_participation_enabled is False

    scheduler = WarmupScheduler()
    assert scheduler.enable_private_conversations is False
    assert scheduler.enable_group_chats is False
    assert scheduler.enable_real_chat_participation is False


def test_behavior_profile_is_secret_persistent_and_account_independent(
    tmp_path, monkeypatch
) -> None:
    db_path = tmp_path / "sessions.db"
    monkeypatch.setattr(database, "DATABASE_PATH", str(db_path))
    database.init_database()

    first = database.get_behavioral_profile(101)
    second = database.get_behavioral_profile(101)
    other = database.get_behavioral_profile(102)
    regenerated = database.generate_behavioral_profile(101)

    assert first == second
    assert first != other
    assert first != regenerated
    assert first["timing"] != other["timing"]
    assert first["random_seed"] != other["random_seed"]
    assert database.get_daily_activity_count(
        101, 2, 5
    ) == database.get_daily_activity_count(101, 2, 5)


def test_new_account_enrollment_is_not_helper_or_banned(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    account_id = database.add_account("new-session", "test-phone", country="test")
    account = database.get_account_by_id(account_id)
    assert account["account_type"] == "warmup"
    assert account["is_active"] == 1
    assert account["is_banned"] == 0
    assert account["is_frozen"] == 0
    assert account["is_deleted"] == 0


def test_database_connection_uses_busy_timeout(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    with database.get_db_connection() as conn:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 30000


def test_scheduler_and_writer_models_have_independent_configuration() -> None:
    assert settings.warmup_planner_model
    assert settings.warmup_writer_model
    assert settings.warmup_passive_shared_enabled is False
    assert settings.warmup_readiness_enforce is False
    assert settings.warmup_order_coexistence == "exclusive"


def test_pilot_allowlist_limits_accounts() -> None:
    assert settings.warmup_pilot_account_ids == ""
    scheduler = WarmupScheduler()
    monkeypatch_ids = "401, 402"
    monkeypatch = settings.warmup_pilot_account_ids
    settings.warmup_pilot_account_ids = monkeypatch_ids
    try:
        assert scheduler._pilot_account_ids() == {401, 402}
        assert scheduler._is_pilot_account(401) is True
        assert scheduler._is_pilot_account(403) is False
        assert scheduler._social_processing_allowed() is False
    finally:
        settings.warmup_pilot_account_ids = monkeypatch


def test_passive_read_blocks_all_engagement_mutations(monkeypatch) -> None:
    client = AsyncMock()
    client.get_session_info.return_value = {"is_premium": False}
    client.resolve_peer.return_value = {
        "success": True,
        "input_peer": {"channel_id": 1},
        "chat_type": "channel",
    }
    client.get_peer_dialog.return_value = {
        "success": True,
        "unread_count": 1,
        "read_inbox_max_id": 0,
        "top_message": 1,
    }
    client.invoke_raw.return_value = {
        "result": {
            "messages": [
                {
                    "id": 1,
                    "message": "offline text",
                    "reactions": {"results": [{"reaction": {"emoticon": "👍"}}]},
                }
            ]
        }
    }
    client.mark_history_read.return_value = {}
    monkeypatch.setattr(executor_module.asyncio, "sleep", AsyncMock())

    executor = executor_module.ActionExecutor(client)
    executor._current_profile = {
        "reading": {
            "speed_min": 1,
            "speed_max": 1,
            "max_read_time": 0,
            "thinking_time_min": 0,
            "thinking_time_max": 0,
        },
        "engagement": {
            "skip_probability": 0,
            "react_probability": 1,
            "save_probability_long": 1,
            "save_probability_short": 1,
        },
    }
    executor._passive_only = True

    result = asyncio.run(
        executor._read_messages(
            "offline-session",
            {"channel_username": "@offline", "duration_seconds": 0},
        )
    )

    assert result["reactions_sent"] == 0
    assert result["messages_saved"] == 0
    assert "sponsored_ads_count" not in result
    client.send_reaction.assert_not_called()
    client.get_sponsored_messages.assert_not_called()
    client.view_sponsored_message.assert_not_called()
    assert "ForwardMessages" not in str(client.invoke_raw.call_args_list)


def test_legacy_warmup_rejects_non_pilot_before_llm(monkeypatch) -> None:
    previous = settings.warmup_pilot_account_ids
    settings.warmup_pilot_account_ids = "999"
    monkeypatch.setattr(main_module, "warmup_scheduler", WarmupScheduler())
    monkeypatch.setattr(main_module, "get_account", lambda _: {"id": 1})
    monkeypatch.setattr(main_module, "llm_agent", AsyncMock())
    try:
        with pytest.raises(HTTPException) as error:
            asyncio.run(
                main_module.warmup_session(
                    "non-pilot",
                    background_tasks=AsyncMock(),
                    request=None,
                    token_info={},
                )
            )
        assert error.value.status_code == 403
        main_module.llm_agent.generate_action_plan.assert_not_called()
    finally:
        settings.warmup_pilot_account_ids = previous

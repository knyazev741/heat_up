"""Offline production-safety regressions for HitUp warmup."""

from __future__ import annotations

import database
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

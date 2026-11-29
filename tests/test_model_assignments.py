"""Offline independent planner/writer assignment regressions."""

from __future__ import annotations

import asyncio
from unittest.mock import Mock

import pytest

import database
from config import settings
from conversation_agent import ConversationAgent
from llm_agent import ActionPlannerAgent
from model_assignments import (
    ModelAssignmentConflictError,
    assign_model,
    resolve_model,
)


def _init_db(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()


def _response(text: str):
    return Mock(choices=[Mock(message=Mock(content=text))])


def test_assignments_are_independent_and_cas_protected(tmp_path, monkeypatch) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 301
    assert resolve_model(account_id, "PLANNER") == settings.warmup_planner_model
    assert resolve_model(account_id, "WRITER") == settings.warmup_writer_model

    planner = assign_model(account_id, "PLANNER", "planner-v2", expected_revision=1)
    writer = assign_model(account_id, "WRITER", "writer-v2", expected_revision=1)
    assert planner["revision"] == 2
    assert writer["revision"] == 2
    assert resolve_model(account_id, "PLANNER") == "planner-v2"
    assert resolve_model(account_id, "WRITER") == "writer-v2"

    with database.get_db_connection() as conn:
        rows = conn.execute(
            "SELECT role, model, revision FROM warmup_model_assignments WHERE account_id = ? ORDER BY role",
            (account_id,),
        ).fetchall()
    assert [(row["role"], row["model"], row["revision"]) for row in rows] == [
        ("PLANNER", "planner-v2", 2),
        ("WRITER", "writer-v2", 2),
    ]

    with pytest.raises(ModelAssignmentConflictError):
        assign_model(account_id, "PLANNER", "stale-model", expected_revision=1)
    assert resolve_model(account_id, "PLANNER") == "planner-v2"


def test_runtime_uses_persisted_planner_and_writer_independently(
    tmp_path, monkeypatch
) -> None:
    _init_db(tmp_path, monkeypatch)
    account_id = 302
    assign_model(account_id, "PLANNER", "planner-test-model")
    assign_model(account_id, "WRITER", "writer-test-model")

    planner = ActionPlannerAgent()
    planner._build_prompt = Mock(return_value="offline prompt")
    planner.client.chat.completions.create = Mock(return_value=_response("[]"))
    asyncio.run(
        planner.generate_action_plan(
            "offline-session",
            account_data={"id": account_id, "warmup_stage": 1},
            persona_data={},
        )
    )
    assert (
        planner.client.chat.completions.create.call_args.kwargs["model"]
        == "planner-test-model"
    )

    writer = ConversationAgent()
    writer.client.chat.completions.create = Mock(
        return_value=_response("Расскажи, что нового в проекте?")
    )
    asyncio.run(
        writer.generate_conversation_starter(
            {
                "account_id": account_id,
                "generated_name": "Анна",
                "interests": ["технологии"],
            },
            {"generated_name": "Максим", "interests": ["технологии"]},
            common_context="общий технический канал",
        )
    )
    assert (
        writer.client.chat.completions.create.call_args.kwargs["model"]
        == "writer-test-model"
    )

"""End-to-end offline checks for the full HitUp warmup runtime."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest

import database
import warmup_runtime as runtime_module
from ks_api.application.warmup.episodes import PlanWarmupEpisodeUseCase
from config import settings
from ks_core.schema.warmup import (
    BehaviorPlan,
    ScenarioMode,
    WarmupActionOutcome,
    WarmupExperimentArm,
    WarmupHealth,
    WarmupProgramState,
    WarmupTarget,
    WorkMode,
    WorkType,
)
from warmup_runtime import FullWarmupRuntime
from warmup_sqlite import (
    WarmupBehaviorPlanRepository,
    WarmupProgramRepository,
    WarmupTargetRepository,
)

from .helpers import NOW


@pytest.fixture(autouse=True)
def _full_logic_flags(monkeypatch):
    monkeypatch.setattr(settings, "warmup_full_logic_enabled", True)
    monkeypatch.setattr(settings, "warmup_passive_enabled", True)
    monkeypatch.setattr(settings, "warmup_community_enabled", True)
    monkeypatch.setattr(settings, "warmup_passive_shared_enabled", False)
    monkeypatch.setattr(settings, "warmup_order_coexistence", "exclusive")
    yield
    monkeypatch.undo()


@pytest.fixture
def sqlite_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    with database.get_db_connection() as conn:
        conn.execute(
            "INSERT INTO accounts (id, session_id, phone_number, account_type, warmup_stage) VALUES (42, ?, ?, 'warmup', 1)",
            ("runtime-session", "test"),
        )
    return database


def _runtime() -> FullWarmupRuntime:
    settings.warmup_full_logic_enabled = True
    settings.warmup_passive_enabled = True
    settings.warmup_community_enabled = True
    runtime = FullWarmupRuntime(telegram=AsyncMock())
    runtime._experiment.arm_for = AsyncMock(return_value=WarmupExperimentArm.COMMUNITY)
    runtime.read_executor._read_messages = AsyncMock(
        return_value={"status": "completed", "messages_read": 3, "reactions_sent": 0, "messages_saved": 0}
    )
    runtime.telegram.resolve_peer = AsyncMock(return_value={"input_peer": {"channel_id": 100}})
    runtime.telegram.get_peer_dialog = AsyncMock(return_value={"dialog": {}})
    runtime.telegram.get_chat_history = AsyncMock(return_value={"result": {"messages": []}})
    runtime._behavior_generator.replan = lambda instance, *, plan_epoch, now=None: BehaviorPlan(
        behavior_id=instance.behavior_id,
        plan_epoch=plan_epoch,
        not_before=datetime.now(UTC) - timedelta(seconds=1),
        goal="read_updates",
    )
    return runtime


async def _target(
    account_id: int, *, peer_id: int = 100, username: str = "@runtime"
) -> None:
    await WarmupTargetRepository().upsert(
        WarmupTarget(
            account_id=account_id,
            peer_id=peer_id,
            peer_type="channel",
            username=username,
            status="ELIGIBLE",
            topics=["technology"],
            language="ru",
            discussion_allowed=True,
            membership="joined",
            created_at=NOW,
            updated_at=NOW,
        )
    )


async def _two_joined_targets(account_id: int) -> None:
    await _target(account_id)
    await _target(account_id, peer_id=101, username="@runtime_two")


@pytest.mark.asyncio
async def test_full_runtime_read_cycle_persists_action_and_observation(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(runtime_module, "verify_account_status_via_api", AsyncMock(return_value=None))
    await _two_joined_targets(42)

    await runtime.warmup_account(42)

    program = await runtime.programs.get_or_raise(42)
    assert program.health.value == "healthy"
    with sqlite_db.get_db_connection() as conn:
        action = conn.execute("SELECT outcome, state FROM warmup_action_records").fetchone()
        observation = conn.execute("SELECT COUNT(*) FROM warmup_target_observations").fetchone()[0]
        episode = conn.execute("SELECT state FROM warmup_episode_records").fetchone()
    assert action["outcome"] == WarmupActionOutcome.SUCCEEDED.value
    assert episode["state"] == "completed"
    assert observation == 1
    assert (await runtime.subscriptions.list(account_id=42))[0]["peer_id"] == 100


@pytest.mark.asyncio
async def test_community_comment_with_zero_work_fence_marks_one_shot(sqlite_db) -> None:
    runtime = _runtime()
    runtime._writer = AsyncMock()
    runtime._writer.write = AsyncMock(return_value="огонь")
    runtime.telegram.send_reply = AsyncMock(
        return_value={"success": True, "message_id": 99}
    )
    await _target(42)
    stored = await runtime.targets.get_by_peer(
        account_id=42, peer_type="channel", peer_id=100
    )
    target = runtime._target_dict(stored)
    target.update({"message_id": 55, "text": "context post"})
    program = await runtime._ensure_program(42)
    now = datetime.now(UTC)
    episode = await PlanWarmupEpisodeUseCase(
        programs=runtime.programs,
        episodes=runtime.episodes,
        planner=runtime._planner_client(),
        experiment=runtime._experiment,
    ).execute(
        account_id=42,
        goal="comment_on_post",
        planned_start=now,
        planned_end=now + timedelta(minutes=30),
        expected_work_fence=program.work_fence,
        target=target,
        operation_id="community-comment-zero-fence",
        mode_override=ScenarioMode.COMMUNITY,
    )
    await runtime._run_episode(episode.episode_uuid, now=now + timedelta(minutes=1))

    runtime.telegram.send_reply.assert_awaited_once()
    current = await runtime.episodes.get_or_raise(episode.episode_uuid)
    assert current.state.value == "completed"
    with sqlite_db.get_db_connection() as conn:
        row = conn.execute(
            "SELECT state, thread_epoch FROM warmup_conversations"
        ).fetchone()
    assert row[0] == "ONE_SHOT_COMPLETE"
    assert row[1] == 1


@pytest.mark.asyncio
async def test_full_runtime_shared_comment_is_one_shot(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(settings, "warmup_passive_shared_enabled", True)
    monkeypatch.setattr(settings, "warmup_order_coexistence", "passive_shared")
    monkeypatch.setattr(
        runtime_module,
        "verify_account_status_via_api",
        AsyncMock(return_value={"passive_only": True, "status": 1, "work_id": 42}),
    )
    runtime._experiment.arm_for = AsyncMock(return_value=WarmupExperimentArm.SHARED_EXPERIMENT)
    runtime._behavior_generator.replan = lambda instance, *, plan_epoch, now=None: BehaviorPlan(
        behavior_id=instance.behavior_id,
        plan_epoch=plan_epoch,
        not_before=datetime.now(UTC) - timedelta(seconds=1),
        goal="comment_on_post",
    )
    runtime._writer = AsyncMock()
    runtime._writer.write = AsyncMock(return_value="огонь")
    runtime.telegram.send_reply = AsyncMock(return_value={"success": True, "message_id": 99})
    await _two_joined_targets(42)
    runtime.telegram.get_chat_history = AsyncMock(
        return_value={"result": {"messages": [{"id": 55, "message": "context post"}]}}
    )

    program = await runtime._ensure_program(42)
    await runtime._attach(program, mode=WorkMode.PASSIVE_SHARED, work_id=42, now=NOW)
    await runtime.coordinator.attach(
        account_id=42,
        work_id=42,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_fence=1,
    )
    await runtime._plan_next(account_id=42, now=datetime.now(UTC))
    await runtime.run_due(account_id=42)
    await runtime.warmup_account(42)

    runtime.telegram.send_reply.assert_awaited_once()
    program = await runtime.programs.get_or_raise(42)
    assert program.work_mode == WorkMode.PASSIVE_SHARED
    with sqlite_db.get_db_connection() as conn:
        row = conn.execute(
            "SELECT state FROM warmup_conversations "
            "WHERE root_message_id = 55 AND last_outgoing_id = 99 AND state = 'ONE_SHOT_COMPLETE'"
        ).fetchone()
    assert row is not None


@pytest.mark.asyncio
async def test_full_runtime_unknown_is_not_retried_and_reconciles_by_id(sqlite_db) -> None:
    runtime = _runtime()
    runtime.read_executor._read_messages = AsyncMock(side_effect=httpx.TimeoutException("lost outcome"))
    runtime._experiment.arm_for = AsyncMock(return_value=WarmupExperimentArm.PASSIVE)
    await _two_joined_targets(42)
    await runtime._ensure_program(42)
    episode = await runtime._ensure_program(42)
    await runtime._plan_next(account_id=42, now=datetime.now(UTC))
    with sqlite_db.get_db_connection() as conn:
        episode_uuid = conn.execute("SELECT episode_uuid FROM warmup_episode_records").fetchone()[0]

    await runtime._run_episode(episode_uuid, now=datetime.now(UTC))
    await runtime._run_episode(episode_uuid, now=datetime.now(UTC))

    runtime.read_executor._read_messages.assert_awaited_once()
    request_id = f"{episode_uuid}:P02"
    with sqlite_db.get_db_connection() as conn:
        assert conn.execute("SELECT outcome FROM warmup_action_records WHERE request_id = ?", (request_id,)).fetchone()[0] == "unknown"

    await runtime.reconcile_unknown_with_evidence(
        request_id=request_id,
        task_uuid=request_id,
        success=True,
        result={"message_id": 1},
    )
    with sqlite_db.get_db_connection() as conn:
        assert conn.execute("SELECT outcome FROM warmup_action_records WHERE request_id = ?", (request_id,)).fetchone()[0] == "reconciled_success"


@pytest.mark.asyncio
async def test_warmup_only_rejects_reserved_accounts(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(settings, "warmup_only_enroll", True)
    monkeypatch.setattr(
        runtime_module,
        "verify_account_status_via_api",
        AsyncMock(return_value={"passive_only": False, "reserved_for": 1001, "status": 0}),
    )
    await _target(42)
    await runtime.warmup_account(42)
    with sqlite_db.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM warmup_episode_records").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_warmup_only_allows_unreserved_healthy_account(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(settings, "warmup_only_enroll", True)
    monkeypatch.setattr(
        runtime_module,
        "verify_account_status_via_api",
        AsyncMock(return_value={"passive_only": False, "reserved_for": None, "status": 0}),
    )
    await _two_joined_targets(42)
    await runtime.warmup_account(42)
    await runtime._plan_next(account_id=42, now=datetime.now(UTC))
    await runtime.run_due(account_id=42, now=datetime.now(UTC) + timedelta(minutes=1))
    with sqlite_db.get_db_connection() as conn:
        assert conn.execute("SELECT outcome FROM warmup_action_records").fetchone()[0] == "succeeded"


@pytest.mark.asyncio
async def test_fresh_account_discovers_targets_and_joins(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(settings, "warmup_passive_enabled", True)
    monkeypatch.setattr(
        runtime_module,
        "verify_account_status_via_api",
        AsyncMock(return_value=None),
    )
    search = AsyncMock(
        return_value=[{"chat_username": "@learn_python", "chat_title": "Python", "chat_type": "channel"}]
    )
    monkeypatch.setattr("search_agent.SearchAgent.find_relevant_chats", search)
    runtime.telegram.join_chat = AsyncMock(return_value={"success": True})
    runtime._execute_action = AsyncMock(
        return_value={"status": "completed", "joined": True, "already_member": False}
    )

    await runtime.warmup_account(42)

    search.assert_awaited_once()
    with sqlite_db.get_db_connection() as conn:
        targets = conn.execute("SELECT username, membership FROM warmup_targets").fetchall()
        episodes = conn.execute("SELECT state, json_extract(data, '$.goal') FROM warmup_episode_records").fetchall()
    assert targets and targets[0]["username"] == "@learn_python"
    assert any(row[1] == "join_target" for row in episodes)


@pytest.mark.asyncio
async def test_account_with_one_joined_target_joins_second_candidate(sqlite_db) -> None:
    runtime = _runtime()
    await _target(42)
    await WarmupTargetRepository().upsert(
        WarmupTarget(
            account_id=42,
            peer_id=200,
            peer_type="channel",
            username="@second_channel",
            status="ELIGIBLE",
            topics=["technology"],
            language="ru",
            discussion_allowed=False,
            membership="not_joined",
            created_at=NOW,
            updated_at=NOW,
        )
    )
    await runtime._ensure_program(42)
    await runtime._plan_next(account_id=42, now=datetime.now(UTC))

    with sqlite_db.get_db_connection() as conn:
        rows = conn.execute(
            "SELECT state, json_extract(data, '$.goal'), "
            "json_extract(data, '$.target.username') FROM warmup_episode_records"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0]["state"] == "scheduled"
    assert rows[0][1] == "join_target"
    assert rows[0][2] == "@second_channel"


@pytest.mark.asyncio
async def test_join_marks_membership_even_with_linked_chat(sqlite_db) -> None:
    runtime = _runtime()
    await _target(42)
    stored = await runtime.targets.get_by_peer(
        account_id=42, peer_type="channel", peer_id=100
    )
    stored.linked_chat_id = 2509548897
    stored.membership = "not_joined"
    await runtime.targets.upsert(stored)
    program = await runtime._ensure_program(42)
    now = datetime.now(UTC)
    episode = await PlanWarmupEpisodeUseCase(
        programs=runtime.programs,
        episodes=runtime.episodes,
        planner=runtime._planner_client(),
        experiment=runtime._experiment,
    ).execute(
        account_id=42,
        goal="join_target",
        planned_start=now,
        planned_end=now + timedelta(minutes=30),
        expected_work_fence=program.work_fence,
        target=runtime._target_dict(stored),
        mode_override=ScenarioMode.PASSIVE,
    )
    runtime._execute_action = AsyncMock(
        return_value={"status": "completed", "joined": True, "already_member": False}
    )
    await runtime._run_episode(episode.episode_uuid, now=now + timedelta(minutes=1))

    updated = await runtime.targets.get_by_peer(
        account_id=42, peer_type="channel", peer_id=100
    )
    assert updated.membership == "joined"


@pytest.mark.asyncio
async def test_ks_go_channel_resolution_preserves_real_peer_id(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(
        runtime_module,
        "get_account_by_id",
        lambda _account_id: {"id": 42, "session_id": "1159", "provider": "ks_go"},
    )

    class FakeKsGoClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def resolve_channel(self, account_id, username):
            assert account_id == 1159
            assert username == "@pythonlib"
            return {"id": 1006503122, "is_broadcast": True}

    monkeypatch.setattr(runtime_module, "KsGoClient", lambda: FakeKsGoClient())
    resolved = await runtime._verify_channels(42, ["@pythonlib"])
    assert resolved == [{"username": "@pythonlib", "peer_id": 1006503122, "peer_type": "channel", "linked_chat_id": None}]


@pytest.mark.asyncio
async def test_healthy_evidence_resumes_incident_hold(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    program = await runtime._ensure_program(42)
    program.state = WarmupProgramState.INCIDENT_HOLD
    program.health = WarmupHealth.DEGRADED
    await runtime.programs.save(program, expected_state_version=program.state_version)
    monkeypatch.setattr(
        runtime_module,
        "verify_account_status_via_api",
        AsyncMock(return_value={"reason": None, "passive_only": False, "reserved_for": None, "status": 0}),
    )
    await _two_joined_targets(42)
    await runtime.warmup_account(42)
    recovered = await runtime.programs.get_or_raise(42)
    assert recovered.state == WarmupProgramState.WARMING
    assert recovered.health == WarmupHealth.HEALTHY


@pytest.mark.asyncio
async def test_future_episode_cannot_run_early(sqlite_db) -> None:
    runtime = _runtime()
    await _target(42)
    program = await runtime._ensure_program(42)
    start = datetime.now(UTC) + timedelta(days=1)
    episode = await PlanWarmupEpisodeUseCase(
        programs=runtime.programs,
        episodes=runtime.episodes,
        planner=None,
        experiment=None,
    ).execute(
        account_id=42,
        goal="read_updates",
        planned_start=start,
        planned_end=start + timedelta(minutes=30),
        expected_work_fence=program.work_fence,
        target={"target_id": 1, "peer_id": 100, "peer_type": "channel", "username": "@runtime", "membership": "joined"},
    )
    await runtime._run_episode(episode.episode_uuid, now=datetime.now(UTC))
    current = await runtime.episodes.get_or_raise(episode.episode_uuid)
    assert current.state.value == "scheduled"
    with sqlite_db.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM warmup_action_records").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_fresh_target_selects_requested_message_not_latest(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(
        runtime_module,
        "get_account_by_id",
        lambda _account_id: {"id": 42, "session_id": "1166", "provider": "ks_go"},
    )

    class FakeKsGoClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def resolve_channel(self, account_id, username):
            return None

        async def get_chat_history(self, account_id, username, *, limit):
            assert limit == 20
            return [
                {"id": 12295, "text": "❤️"},
                {"id": 12292, "text": "Nissan Silvia S15 — подробный пост"},
            ]

    monkeypatch.setattr(runtime_module, "KsGoClient", lambda: FakeKsGoClient())
    fresh = await runtime._fresh_target(
        {"username": "@JDM_Live", "message_id": 12292},
        account_id=42,
    )
    assert fresh["message_id"] == 12292
    assert "Silvia" in fresh["text"]
    assert not fresh.get("context_stale")


def test_target_dict_preserves_linked_chat_id() -> None:
    runtime = _runtime()
    target = WarmupTarget(
        id=1,
        account_id=42,
        peer_id=100,
        peer_type="channel",
        username="@linked",
        status="ELIGIBLE",
        membership="joined",
        linked_chat_id=1493249585,
        created_at=NOW,
        updated_at=NOW,
    )
    assert runtime._target_dict(target)["linked_chat_id"] == 1493249585


@pytest.mark.asyncio
async def test_fresh_target_resolves_and_persists_linked_chat_id(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    await _target(42)
    stored = await runtime.targets.get_by_peer(
        account_id=42, peer_type="channel", peer_id=100
    )
    stored.linked_chat_id = None
    await runtime.targets.upsert(stored)
    monkeypatch.setattr(
        runtime_module,
        "get_account_by_id",
        lambda _account_id: {"id": 42, "session_id": "1167", "provider": "ks_go"},
    )

    class FakeKsGoClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get_chat_history(self, account_id, username, *, limit):
            return []

        async def resolve_channel(self, account_id, username):
            return {"id": 100, "is_broadcast": True, "linked_chat_id": 2509548897}

        async def list_dialogs(self, account_id):
            return [
                {
                    "target": {
                        "peer": {
                            "id": 2509548897,
                            "type": "channel",
                            "access_hash": "hash",
                        }
                    },
                    "status": {"kind": "member"},
                }
            ]

        async def run_task(self, account_id, method, payload, **kwargs):
            assert method == "getFullChannel"
            return {
                "result": {
                    "channel": {
                        "raw": {
                            "banned_rights": {},
                            "default_banned_rights": {},
                        }
                    }
                }
            }

    monkeypatch.setattr(runtime_module, "KsGoClient", lambda: FakeKsGoClient())
    fresh = await runtime._fresh_target(
        {"target_id": stored.id, "peer_id": 100, "peer_type": "channel", "username": "@runtime"},
        account_id=42,
    )
    assert fresh["linked_chat_id"] == 2509548897
    assert fresh["discussion_allowed"] is True
    persisted = await runtime.targets.get_by_peer(
        account_id=42, peer_type="channel", peer_id=100
    )
    assert persisted.linked_chat_id == 2509548897



@pytest.mark.asyncio
async def test_linked_comment_requires_actual_discussion_membership(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(
        runtime_module,
        "get_account_by_id",
        lambda _account_id: {"id": 42, "session_id": "1159", "provider": "ks_go"},
    )

    class FakeKsGoClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def list_dialogs(self, account_id):
            return [
                {
                    "target": {"peer": {"id": 2509548897, "type": "channel"}},
                    "status": {"kind": "left"},
                }
            ]

        async def get_chat_history(self, account_id, username, *, limit):
            return [{"id": 12292, "text": "Nissan Silvia S15"}]

    monkeypatch.setattr(runtime_module, "KsGoClient", lambda: FakeKsGoClient())
    fresh = await runtime._fresh_target(
        {"username": "@JDM_Live", "message_id": 12292, "linked_chat_id": 2509548897},
        account_id=42,
    )
    assert fresh["discussion_allowed"] is False


@pytest.mark.asyncio
async def test_linked_comment_denied_when_send_plain_is_forbidden(sqlite_db, monkeypatch) -> None:
    runtime = _runtime()
    monkeypatch.setattr(
        runtime_module,
        "get_account_by_id",
        lambda _account_id: {"id": 42, "session_id": "1163", "provider": "ks_go"},
    )

    class FakeKsGoClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def list_dialogs(self, account_id):
            return [
                {
                    "target": {"peer": {"id": 1474709265, "access_hash": "hash"}},
                    "status": {"kind": "member"},
                }
            ]

        async def run_task(self, account_id, method, payload, **kwargs):
            assert method == "getFullChannel"
            return {
                "result": {
                    "channel": {
                        "raw": {
                            "default_banned_rights": {"send_plain": True},
                            "banned_rights": {},
                        }
                    }
                }
            }

        async def get_chat_history(self, account_id, username, *, limit):
            return [{"id": 3636, "text": "post"}]

    monkeypatch.setattr(runtime_module, "KsGoClient", lambda: FakeKsGoClient())
    fresh = await runtime._fresh_target(
        {"username": "@pxldevil", "message_id": 3636, "linked_chat_id": 1474709265},
        account_id=42,
    )
    assert fresh["discussion_allowed"] is False
    assert fresh["discussion_block_reason"] == "default_banned_rights:text_restricted"

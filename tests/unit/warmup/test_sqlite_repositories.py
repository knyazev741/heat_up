"""Real SQLite integration checks for approved warmup repositories."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

import database
from ks_api.application.warmup.conversations import MarkWarmupOneShotCompleteUseCase
from ks_api.application.warmup.episodes import (
    AdmitWarmupActionUseCase,
    ApplyWarmupActionOutcomeUseCase,
    MarkWarmupActionSubmittedUseCase,
    PlanWarmupEpisodeUseCase,
)
from ks_api.application.warmup.handoff import CompleteWarmupHandoffDrainUseCase
from ks_api.application.warmup.incidents import WarmupIncidentService
from ks_api.application.warmup.programs import (
    BeginWarmupHandoffUseCase,
    CompleteWarmupHandoffUseCase,
    DetachWarmupWorkUseCase,
    EnrollWarmupAccountUseCase,
    EvaluateWarmupReadinessUseCase,
)
from ks_api.application.warmup.reconcile import ReconcileWarmupUnknownActionUseCase
from ks_api.database.uow.unit_of_work import unit_of_work
from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_api.domain.warmup.capabilities import WarmupCapabilityPolicy
from ks_api.domain.warmup.errors import WarmupProgramNotFoundError
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import (
    ModelProfile,
    ModelRole,
    WarmupActionClass,
    WarmupActionOutcome,
    WarmupHandoffState,
    WarmupProgramState,
    WarmupTarget,
    WorkMode,
    WorkType,
)
from ks_core.warmup.models import WarmupModelSettings, model_assignment_from_env
from warmup_sqlite import (
    init_warmup_schema,
    WarmupBehaviorProfileRepository,
    WarmupConversationRepository,
    WarmupHandoffRepository,
    WarmupKnowledgeRepository,
    WarmupModelAssignmentRepository,
    WarmupOutboxRepository,
    WarmupProgramRepository,
    WarmupTargetObservationRepository,
    WarmupTargetRepository,
    WarmupWorkAssignmentRepository,
)

from .helpers import NOW, make_program


@pytest.fixture
def sqlite_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    return database


def _programs():
    return WarmupProgramRepository()


def _outbox():
    return WarmupOutboxRepository()


def _generator():
    return BehaviorInstanceGenerator(seed_factory=lambda: 123, id_factory=lambda: "behavior-sqlite")


@pytest.mark.asyncio
async def test_full_program_handoff_cycle_on_real_sqlite(sqlite_db) -> None:
    programs = _programs()
    domain = WarmupReadinessDomainService()
    outbox = _outbox()
    behavior_profiles = WarmupBehaviorProfileRepository()
    enroll = EnrollWarmupAccountUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        behavior_generator=_generator(),
        behavior_profiles=behavior_profiles,
    )
    program = await enroll.execute(account_id=42)
    await EvaluateWarmupReadinessUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        decisions=__import__("warmup_sqlite").WarmupReadinessDecisionRepository(),
    ).execute(account_id=42, now=NOW)
    handoffs = WarmupHandoffRepository()
    await BeginWarmupHandoffUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        handoffs=handoffs,
    ).execute(account_id=42, work_id=1001, work_type=WorkType.ORDER, work_mode=WorkMode.PASSIVE_SHARED, now=NOW)
    rows = sqlite_db.get_db_connection()
    with rows as conn:
        handoff_uuid = conn.execute("SELECT handoff_uuid FROM warmup_handoffs").fetchone()[0]
    await CompleteWarmupHandoffDrainUseCase(programs=programs, handoffs=handoffs).execute(
        account_id=42, handoff_uuid=handoff_uuid
    )
    attached = await CompleteWarmupHandoffUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        handoffs=handoffs,
        work_assignments=WarmupWorkAssignmentRepository(),
    ).execute(account_id=42, handoff_uuid=handoff_uuid, now=NOW)
    assert attached.state == WarmupProgramState.ATTACHED
    assert attached.work_id == 1001

    detached = await DetachWarmupWorkUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        work_assignments=WarmupWorkAssignmentRepository(),
    ).execute(account_id=42, now=NOW)
    assert detached.state == WarmupProgramState.WARMING
    assert detached.behavior_id == program.behavior_id
    assert detached.last_work_type == WorkType.ORDER
    assert (await handoffs.get_or_raise(handoff_uuid)).state == WarmupHandoffState.COMPLETED


@pytest.mark.asyncio
async def test_episode_action_unknown_reconcile_on_real_sqlite(sqlite_db) -> None:
    programs = _programs()
    await programs.create(make_program())
    episodes = __import__("warmup_sqlite").WarmupEpisodeRepository()
    actions = __import__("warmup_sqlite").WarmupActionRepository()
    episode = await PlanWarmupEpisodeUseCase(programs=programs, episodes=episodes).execute(
        account_id=42,
        goal="read_updates",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
        target={"peer": {"id": 1, "type": "channel"}},
    )
    request_id = "sqlite-action-1"
    action = await AdmitWarmupActionUseCase(
        programs=programs,
        episodes=episodes,
        actions=actions,
        capabilities=WarmupCapabilityPolicy(),
    ).execute(
        episode_uuid=episode.episode_uuid,
        request_id=request_id,
        action_class=WarmupActionClass.BG_READ,
        target={"peer": {"id": 1}},
        payload={},
        context_hash="ctx-1",
        not_before=NOW,
        deadline=NOW + timedelta(minutes=5),
        expected_work_fence=0,
    )
    await MarkWarmupActionSubmittedUseCase(actions=actions).execute(
        request_id=request_id, ks_go_task_uuid="task-1"
    )
    await ApplyWarmupActionOutcomeUseCase(actions=actions).execute(
        request_id=request_id,
        outcome=WarmupActionOutcome.UNKNOWN,
        result=None,
        task_error={"type": "TIMEOUT"},
    )
    reconciled = await ReconcileWarmupUnknownActionUseCase(actions=actions).execute(
        request_id=request_id,
        ks_go_task_uuid="task-1",
        outcome=WarmupActionOutcome.RECONCILED_SUCCESS,
        result={"message_id": 99},
        task_error=None,
    )
    assert reconciled.outcome == WarmupActionOutcome.RECONCILED_SUCCESS
    assert action.episode_id == episode.id


@pytest.mark.asyncio
async def test_targets_models_knowledge_and_observations_on_real_sqlite(sqlite_db) -> None:
    targets = WarmupTargetRepository()
    target = await targets.upsert(
        WarmupTarget(
            account_id=42,
            peer_id=100,
            peer_type="channel",
            username="@example",
            status="ELIGIBLE",
            topics=["technology"],
            membership="joined",
            created_at=NOW,
            updated_at=NOW,
        )
    )
    assert target.id is not None
    assert (await targets.list_eligible(account_id=42, interest="technology"))[0].username == "@example"

    assignments = WarmupModelAssignmentRepository()
    assignment = model_assignment_from_env(WarmupModelSettings())
    await assignments.upsert(account_id=42, assignment=assignment)
    loaded = await assignments.get_by_account_id(42)
    assert loaded.planner.role == ModelRole.PLANNER
    assert loaded.writer.role == ModelRole.WRITER

    with sqlite_db.get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO warmup_knowledge_items
            (version, topic, locale, content, applicability, source_ref, review_state,
             risk_level, valid_from, valid_until, created_at)
            VALUES (1, 'python', 'ru', 'context', 'test', 'source', 'APPROVED',
                    'low', ?, ?, ?)
            """,
            (
                (NOW - timedelta(days=1)).isoformat(),
                (NOW + timedelta(days=1)).isoformat(),
                NOW.isoformat(),
            ),
        )
    knowledge = await WarmupKnowledgeRepository().get_approved(topic="python", locale="ru", now=NOW)
    assert knowledge.version == 1

    observations = WarmupTargetObservationRepository()
    created = await observations.create(account_id=42, target_id=target.id, context={"read": 3}, observed_at=NOW)
    assert created.id is not None
    assert (await observations.list_for_target(account_id=42, target_id=target.id))[0].context == {"read": 3}


@pytest.mark.asyncio
async def test_one_shot_comment_cannot_be_replayed(sqlite_db) -> None:
    use_case = MarkWarmupOneShotCompleteUseCase(conversations=WarmupConversationRepository())
    args = dict(
        account_id=42,
        peer_id=100,
        topic_id=None,
        root_message_id=55,
        thread_epoch=1,
        outgoing_message_id=77,
        context={"post_id": 55},
    )
    completed = await use_case.execute(**args)
    assert completed.state == "ONE_SHOT_COMPLETE"
    with pytest.raises(WarmupProgramNotFoundError):
        await use_case.execute(**args)


@pytest.mark.asyncio
async def test_discovered_chats_are_backfilled_as_targets(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    with database.get_db_connection() as conn:
        peer_id = conn.execute(
            """
            INSERT INTO discovered_chats
            (account_id, chat_username, chat_type, is_joined, is_active, discovered_at)
            VALUES (42, '@legacy', 'channel', 1, 1, ?)
            """,
            (datetime.now(UTC).isoformat(),),
        ).lastrowid
    with database.get_db_connection() as conn:
        conn.execute(
            """
            INSERT INTO warmup_targets
            (account_id, peer_id, peer_type, username, status, topics,
             discussion_allowed, membership, created_at, updated_at)
            VALUES (42, ?, 'channel', '@previous_alias', 'DISCOVERED', '[]', 0, 'not_joined', ?, ?)
            """,
            (peer_id, datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat()),
        )
        conn.execute("DELETE FROM warmup_schema_meta")
    init_warmup_schema()
    targets = await WarmupTargetRepository().list_eligible(account_id=42)
    assert len(targets) == 1
    target = targets[0]
    assert target.status == "ELIGIBLE"
    assert target.username == "@legacy"
    assert target.membership == "joined"


@pytest.mark.asyncio
async def test_unit_of_work_rolls_back_all_writes(sqlite_db) -> None:
    programs = _programs()
    with pytest.raises(RuntimeError):
        async with unit_of_work():
            await programs.create(make_program(account_id=777))
            raise RuntimeError("force_rollback")
    assert await programs.get_by_account_id(777) is None


@pytest.mark.asyncio
async def test_closed_program_does_not_reenter_incident_hold(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    programs = WarmupProgramRepository()
    closed = await EnrollWarmupAccountUseCase(
        programs=programs,
        domain=WarmupReadinessDomainService(),
        outbox=WarmupOutboxRepository(),
        behavior_generator=_generator(),
        behavior_profiles=WarmupBehaviorProfileRepository(),
    ).execute(account_id=42)
    await programs.save(closed, expected_state_version=closed.state_version)
    with database.get_db_connection() as conn:
        conn.execute(
            "UPDATE warmup_program_records SET data = json_set(data, '$.state', 'closed') WHERE account_id = 42"
        )
    service = WarmupIncidentService(
        programs=programs,
        domain=WarmupReadinessDomainService(),
        outbox=WarmupOutboxRepository(),
    )
    result = await service.apply(account_id=42, kind="spamblock")
    assert result.state == "closed"


@pytest.mark.asyncio
async def test_target_migration_keeps_single_active_channel_owner(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    with database.get_db_connection() as conn:
        conn.execute("DROP INDEX IF EXISTS idx_warmup_target_username_unique")
        for account_id in (1, 2):
            conn.execute(
                """
                INSERT INTO warmup_targets
                (account_id, peer_id, peer_type, username, status, topics,
                 discussion_allowed, membership, created_at, updated_at)
                VALUES (?, ?, 'channel', '@shared', 'ELIGIBLE', '[]', 0, 'joined', ?, ?)
                """,
                (account_id, account_id * 100, datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat()),
            )
        conn.execute("DELETE FROM warmup_schema_meta")
    init_warmup_schema()
    with database.get_db_connection() as conn:
        active = conn.execute(
            "SELECT account_id FROM warmup_targets WHERE username = '@shared' AND status != 'REJECTED'"
        ).fetchall()
        rejected = conn.execute(
            "SELECT COUNT(*) FROM warmup_targets WHERE username = '@shared' AND status = 'REJECTED'"
        ).fetchone()[0]
    assert len(active) == 1
    assert rejected == 1
    assert await WarmupTargetRepository().reserved_usernames(exclude_account_id=active[0][0] + 100) == {"@shared"}

"""One-account KS GO smoke test: join one channel, read it, persist Episode/Action."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from database import get_db_connection
from ks_api.application.warmup.episodes import PlanWarmupEpisodeUseCase
from ks_core.schema.warmup import ScenarioMode
from scheduler import WarmupScheduler
from warmup_sqlite import WarmupTargetRepository

LOCAL_ID = 735
KS_GO_ID = 1148
USERNAME = "@pythonlib"


async def main() -> None:
    scheduler = WarmupScheduler()
    runtime = scheduler.full_runtime
    runtime._experiment = None

    status = await runtime._ks_go_status({"session_id": str(KS_GO_ID)})
    print("STATUS", status)

    target = await WarmupTargetRepository().upsert(
        __import__("ks_core.schema.warmup", fromlist=["WarmupTarget"]).WarmupTarget(
            account_id=LOCAL_ID,
            peer_id=KS_GO_ID,
            peer_type="channel",
            username=USERNAME,
            status="ELIGIBLE",
            language="en",
            topics=["python"],
            discussion_allowed=False,
            membership="not_joined",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
    )
    print("TARGET", target.id)

    now = datetime.now(UTC)
    join_episode = await PlanWarmupEpisodeUseCase(
        programs=runtime.programs,
        episodes=runtime.episodes,
        planner=None,
        experiment=None,
    ).execute(
        account_id=LOCAL_ID,
        goal="join_target",
        planned_start=now,
        planned_end=now + timedelta(minutes=30),
        expected_work_fence=0,
        target={
            "target_id": target.id,
            "peer_id": KS_GO_ID,
            "peer_type": "channel",
            "username": USERNAME,
            "topics": ["python"],
            "language": "en",
            "membership": "not_joined",
            "discussion_allowed": False,
        },
        operation_id=f"ks-go-join-{LOCAL_ID}",
        mode_override=ScenarioMode.PASSIVE,
    )
    await runtime.run_due(account_id=LOCAL_ID, now=now + timedelta(minutes=1))
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT state, json_extract(data, '$.reason') FROM warmup_episode_records WHERE episode_uuid = ?",
            (join_episode.episode_uuid,),
        ).fetchone()
        print("JOIN_EPISODE", tuple(row) if row else None)

    read_episode = await PlanWarmupEpisodeUseCase(
        programs=runtime.programs,
        episodes=runtime.episodes,
        planner=None,
        experiment=None,
    ).execute(
        account_id=LOCAL_ID,
        goal="read_updates",
        planned_start=now + timedelta(minutes=2),
        planned_end=now + timedelta(minutes=32),
        expected_work_fence=0,
        target={
            "target_id": target.id,
            "peer_id": KS_GO_ID,
            "peer_type": "channel",
            "username": USERNAME,
            "topics": ["python"],
            "language": "en",
            "membership": "joined",
            "discussion_allowed": False,
        },
        operation_id=f"ks-go-read-{LOCAL_ID}",
        mode_override=ScenarioMode.PASSIVE,
    )
    await runtime.run_due(account_id=LOCAL_ID, now=now + timedelta(minutes=3))
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT state, json_extract(data, '$.reason') FROM warmup_episode_records WHERE episode_uuid = ?",
            (read_episode.episode_uuid,),
        ).fetchone()
        print("READ_EPISODE", tuple(row) if row else None)
        actions = conn.execute(
            "SELECT request_id, action_class, state, outcome, json_extract(data, '$.result') "
            "FROM warmup_action_records WHERE account_id = ? ORDER BY updated_at",
            (LOCAL_ID,),
        ).fetchall()
        for action in actions:
            print("ACTION", tuple(action)[:4], str(tuple(action)[4])[:200])


asyncio.run(main())
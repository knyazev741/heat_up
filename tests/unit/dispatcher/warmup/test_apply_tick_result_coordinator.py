from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from ks_go_sdk_python._generated.models import (
    Peer,
    SendMessageResult,
    Target,
    TaskBodySendMessageResult,
    TaskPriority,
    TaskStatus,
)
from sqlalchemy import delete, select

from ks_core.schema.warmup import WorkMode, WorkType
from ks_dispatcher.application.apply_tick_result import ApplyTickResultUseCase
from ks_dispatcher.database.models import DispatchInflightTask, OrderChatDispatch
from ks_dispatcher.database.session import async_session_factory
from ks_dispatcher.warmup.coordinator import AccountWorkCoordinator


@pytest.mark.asyncio
async def test_terminal_releases_the_exact_work_permit() -> None:
    task_uuid = UUID(int=0x99)
    async with async_session_factory() as s:
        await s.execute(delete(DispatchInflightTask).where(DispatchInflightTask.ks_go_task_uuid == str(task_uuid)))
        await s.execute(delete(OrderChatDispatch).where(OrderChatDispatch.order_id == 1))
        await s.commit()

    async with async_session_factory() as s:
        inflight = DispatchInflightTask(
            ks_go_task_uuid=str(task_uuid),
            order_id=1,
            chat_id=-100,
            account_id=1001,
            kind="send",
            dedup_key="slot:0:0",
            submitted_at=datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC).replace(tzinfo=None),
            deadline_at=datetime(2026, 5, 15, 12, 1, 30, tzinfo=UTC).replace(tzinfo=None),
            status="pending",
        )
        s.add(inflight)
        s.add(OrderChatDispatch(order_id=1, chat_id=-100, dispatch_state="joined"))
        await s.commit()
        reservation_id = inflight.id

    coordinator = AccountWorkCoordinator()
    await coordinator.attach(
        account_id=1001,
        work_id=1,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.EXCLUSIVE,
        work_fence=1,
    )
    await coordinator.mark_work_pending(account_id=1001, work_fence=1, request_id=str(reservation_id))
    await coordinator.admit_work(account_id=1001, work_fence=1, request_id=str(reservation_id))

    uc = ApplyTickResultUseCase(
        session_factory=async_session_factory,
        api_client=AsyncMock(),
        post_id_provider=lambda order_id, chat_id: 22,
        work_coordinator=coordinator,
    )
    body = TaskBodySendMessageResult(
        id=task_uuid,
        method="sendMessage",
        status=TaskStatus.COMPLETED,
        priority=TaskPriority.NORMAL,
        created_at=datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC),
        result=SendMessageResult(message_id=999, sent=True, target=Target(peer=Peer(id=-100, type="channel"))),
        error=None,
    )

    await uc.execute(body=body)

    snapshot = await coordinator.snapshot(account_id=1001)
    assert snapshot.running_origin is None
    assert not snapshot.work_pending
    assert snapshot.work_mode == WorkMode.EXCLUSIVE

    async with async_session_factory() as s:
        persisted = (
            await s.execute(select(DispatchInflightTask).where(DispatchInflightTask.id == reservation_id))
        ).scalar_one()
    assert persisted.status == "completed"

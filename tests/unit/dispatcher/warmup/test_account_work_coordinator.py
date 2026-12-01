import asyncio

import pytest

from ks_core.schema.warmup import WarmupActionClass, WorkMode, WorkType
from ks_dispatcher.warmup.coordinator import AccountWorkCoordinator, WorkAdmissionError


async def shared_coordinator() -> AccountWorkCoordinator:
    coordinator = AccountWorkCoordinator()
    await coordinator.attach(
        account_id=42,
        work_id=1001,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_fence=1,
    )
    return coordinator


@pytest.mark.asyncio
async def test_shared_rejects_private_action_without_creating_intent() -> None:
    coordinator = await shared_coordinator()

    with pytest.raises(WorkAdmissionError, match="capability_not_allowed"):
        await coordinator.plan_background(
            account_id=42,
            request_id="private-1",
            action_class=WarmupActionClass.BG_PRIVATE,
            work_fence=1,
        )

    snapshot = await coordinator.snapshot(account_id=42)
    assert snapshot.planned_count == 0
    assert snapshot.running_origin is None


@pytest.mark.asyncio
async def test_work_yields_pending_background_and_requires_new_intent() -> None:
    coordinator = await shared_coordinator()
    await coordinator.plan_background(
        account_id=42,
        request_id="comment-1",
        action_class=WarmupActionClass.BG_POST_COMMENT,
        work_fence=1,
    )

    await coordinator.mark_work_pending(account_id=42, work_fence=1)

    with pytest.raises(WorkAdmissionError, match="work_pending"):
        await coordinator.admit_background(account_id=42, request_id="comment-1", work_fence=1)

    permit = await coordinator.admit_work(account_id=42, work_fence=1, request_id="order-send-1")
    await coordinator.complete_permit(permit)
    await coordinator.refresh_background(account_id=42, work_fence=1)
    await coordinator.plan_background(
        account_id=42,
        request_id="comment-2",
        action_class=WarmupActionClass.BG_POST_COMMENT,
        work_fence=1,
    )
    background = await coordinator.admit_background(account_id=42, request_id="comment-2", work_fence=1)

    assert background.origin == "warmup_shared"
    assert background.request_id == "comment-2"
    assert background.request_id != "comment-1"


@pytest.mark.asyncio
async def test_work_waits_for_running_background_without_parallel_execution() -> None:
    coordinator = await shared_coordinator()
    await coordinator.plan_background(
        account_id=42,
        request_id="read-1",
        action_class=WarmupActionClass.BG_READ,
        work_fence=1,
    )
    background = await coordinator.admit_background(account_id=42, request_id="read-1", work_fence=1)

    with pytest.raises(WorkAdmissionError, match="executor_busy"):
        await coordinator.admit_work(account_id=42, work_fence=1, request_id="order-send-1")

    await coordinator.mark_work_pending(account_id=42, work_fence=1)
    await coordinator.complete_permit(background)
    work = await coordinator.admit_work(account_id=42, work_fence=1, request_id="order-send-1")

    assert work.origin == "work"


@pytest.mark.asyncio
async def test_stale_fence_and_terminal_health_block_new_actions() -> None:
    coordinator = await shared_coordinator()

    with pytest.raises(WorkAdmissionError, match="stale_work_fence"):
        await coordinator.plan_background(
            account_id=42,
            request_id="stale-1",
            action_class=WarmupActionClass.BG_READ,
            work_fence=2,
        )

    await coordinator.mark_terminal(account_id=42)
    with pytest.raises(WorkAdmissionError, match="account_terminal"):
        await coordinator.plan_background(
            account_id=42,
            request_id="terminal-1",
            action_class=WarmupActionClass.BG_READ,
            work_fence=1,
        )


@pytest.mark.asyncio
async def test_detach_continues_program_and_allows_future_assignment() -> None:
    coordinator = await shared_coordinator()
    await coordinator.detach(account_id=42, work_fence=2)

    snapshot = await coordinator.snapshot(account_id=42)
    assert snapshot.work_mode == WorkMode.NO_WORK
    assert snapshot.running_origin is None

    await coordinator.attach(
        account_id=42,
        work_id=2001,
        work_type=WorkType.FUTURE_WORK,
        work_mode=WorkMode.EXCLUSIVE,
        work_fence=3,
    )
    assert (await coordinator.snapshot(account_id=42)).work_type == WorkType.FUTURE_WORK


@pytest.mark.asyncio
async def test_duplicate_work_request_is_rejected() -> None:
    coordinator = await shared_coordinator()
    permit = await coordinator.admit_work(account_id=42, work_fence=1, request_id="order-send-1")
    await coordinator.complete_permit(permit)

    with pytest.raises(WorkAdmissionError, match="duplicate_intent"):
        await coordinator.admit_work(account_id=42, work_fence=1, request_id="order-send-1")


@pytest.mark.asyncio
async def test_admission_race_has_only_one_executor() -> None:
    coordinator = await shared_coordinator()
    for index in range(20):
        await coordinator.plan_background(
            account_id=42,
            request_id=f"read-{index}",
            action_class=WarmupActionClass.BG_READ,
            work_fence=1,
        )

    async def admit(index: int):
        try:
            return await coordinator.admit_background(account_id=42, request_id=f"read-{index}", work_fence=1)
        except WorkAdmissionError:
            return None

    permits = await asyncio.gather(*(admit(index) for index in range(20)))
    winners = [permit for permit in permits if permit is not None]

    assert len(winners) == 1
    assert (await coordinator.snapshot(account_id=42)).running_origin == "warmup_shared"


@pytest.mark.asyncio
async def test_yield_permit_before_submit_requires_fresh_intent() -> None:
    coordinator = await shared_coordinator()
    await coordinator.plan_background(
        account_id=42,
        request_id="comment-1",
        action_class=WarmupActionClass.BG_POST_COMMENT,
        work_fence=1,
    )
    permit = await coordinator.admit_background(account_id=42, request_id="comment-1", work_fence=1)

    await coordinator.yield_permit(permit)
    await coordinator.refresh_background(account_id=42, work_fence=1)

    with pytest.raises(WorkAdmissionError, match="duplicate_intent"):
        await coordinator.plan_background(
            account_id=42,
            request_id="comment-1",
            action_class=WarmupActionClass.BG_POST_COMMENT,
            work_fence=1,
        )


@pytest.mark.asyncio
async def test_second_attach_is_rejected_while_assignment_is_active() -> None:
    coordinator = await shared_coordinator()

    with pytest.raises(WorkAdmissionError, match="work_assignment_active"):
        await coordinator.attach(
            account_id=42,
            work_id=1002,
            work_type=WorkType.ORDER,
            work_mode=WorkMode.EXCLUSIVE,
            work_fence=2,
        )


@pytest.mark.asyncio
async def test_work_cannot_start_without_assignment() -> None:
    coordinator = AccountWorkCoordinator()

    with pytest.raises(WorkAdmissionError, match="work_assignment_required"):
        await coordinator.admit_work(account_id=42, work_fence=0, request_id="work-without-assignment")


@pytest.mark.asyncio
async def test_exclusive_mode_rejects_background() -> None:
    coordinator = AccountWorkCoordinator()
    await coordinator.attach(
        account_id=42,
        work_id=1001,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.EXCLUSIVE,
        work_fence=1,
    )

    with pytest.raises(WorkAdmissionError, match="capability_not_allowed"):
        await coordinator.plan_background(
            account_id=42,
            request_id="read-exclusive",
            action_class=WarmupActionClass.BG_READ,
            work_fence=1,
        )


@pytest.mark.asyncio
async def test_no_work_community_allows_join_but_not_private() -> None:
    coordinator = AccountWorkCoordinator()
    await coordinator.plan_background(
        account_id=42,
        request_id="join-community",
        action_class=WarmupActionClass.BG_JOIN,
        work_fence=0,
    )
    permit = await coordinator.admit_background(account_id=42, request_id="join-community", work_fence=0)

    assert permit.origin == "warmup_shared"

    with pytest.raises(WorkAdmissionError, match="capability_not_allowed"):
        await coordinator.plan_background(
            account_id=42,
            request_id="private-community",
            action_class=WarmupActionClass.BG_PRIVATE,
            work_fence=0,
        )

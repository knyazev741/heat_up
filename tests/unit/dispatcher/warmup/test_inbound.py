from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from tests.unit.warmup.helpers import NOW, make_program

from ks_api.application.warmup.incoming import ApplyWarmupIncomingMessageUseCase
from ks_core.schema.warmup import WarmupProgramState, WorkMode, WorkType
from ks_dispatcher.warmup.inbound import WarmupInboundService
from ks_dispatcher.warmup.subscriptions import WarmupSubscriptionService


@pytest.mark.asyncio
async def test_target_subscription_has_empty_keywords_and_is_idempotent() -> None:
    api = AsyncMock()
    api.warmup_targets = AsyncMock(return_value=[{"peer_id": -100123, "peer_type": "channel", "username": "example"}])
    ks_go = AsyncMock()
    service = WarmupSubscriptionService(api=api, ks_go=ks_go)

    await service.ensure_targets(account_id=42)
    await service.ensure_targets(account_id=42)

    ks_go.create_subscription.assert_awaited_once()
    body = ks_go.create_subscription.call_args.kwargs["body"]
    assert body.peer_id == -100123
    assert body.peer_type == "channel"
    assert body.keywords == []


@pytest.mark.asyncio
async def test_incoming_event_is_forwarded_with_real_message_identity() -> None:
    api = AsyncMock()
    service = WarmupInboundService(api=api)
    message = SimpleNamespace(
        id=777,
        peer=SimpleNamespace(id=-100123),
        date=datetime(2026, 11, 25, tzinfo=UTC),
        model_dump=lambda **kwargs: {"id": 777, "text": "question"},
    )
    event = SimpleNamespace(
        account_id=42,
        subscription_id="sub-1",
        message_envelope=SimpleNamespace(message=message),
    )

    await service.handle_incoming(event)

    kwargs = api.warmup_incoming.call_args.kwargs
    assert kwargs["account_id"] == 42
    assert kwargs["peer_id"] == -100123
    assert kwargs["message_id"] == 777
    assert kwargs["subscription_id"] == "sub-1"


class Signals:
    def __init__(self, fresh: bool) -> None:
        self.fresh = fresh
        self.calls = []

    async def create_if_new(self, **kwargs):
        self.calls.append(kwargs)
        return self.fresh


@pytest.mark.asyncio
async def test_community_incoming_creates_reactive_episode_once() -> None:
    signals = Signals(fresh=True)
    plan = AsyncMock()
    plan.execute = AsyncMock(return_value=SimpleNamespace(episode_uuid="reactive-1"))
    programs = AsyncMock()
    programs.get_by_account_id = AsyncMock(return_value=make_program())
    use_case = ApplyWarmupIncomingMessageUseCase(
        programs=programs,
        signals=signals,
        plan=plan,
        conversations=AsyncMock(),
    )

    episode = await use_case.execute(
        account_id=42,
        peer_id=-100123,
        message_id=777,
        subscription_id="sub-1",
        received_at=NOW,
        payload={"text": "question"},
    )

    assert episode is not None
    assert episode.episode_uuid == "reactive-1"
    plan.execute.assert_awaited_once()
    kwargs = plan.execute.call_args.kwargs
    assert kwargs["goal"] == "continue_after_answer"
    assert kwargs["target"]["incoming_message_id"] == 777


@pytest.mark.asyncio
async def test_duplicate_and_shared_incoming_do_not_create_new_turn() -> None:
    plan = AsyncMock()
    programs = AsyncMock()
    programs.get_by_account_id = AsyncMock(
        return_value=make_program(
            state=WarmupProgramState.ATTACHED,
            work_mode=WorkMode.PASSIVE_SHARED,
            work_type=WorkType.ORDER,
        )
    )
    use_case = ApplyWarmupIncomingMessageUseCase(
        programs=programs,
        signals=Signals(fresh=True),
        plan=plan,
        conversations=AsyncMock(),
    )

    result = await use_case.execute(
        account_id=42,
        peer_id=-100123,
        message_id=777,
        subscription_id="sub-1",
        received_at=NOW,
        payload={},
    )
    assert result is None

    programs.get_by_account_id = AsyncMock(return_value=make_program())
    duplicate = ApplyWarmupIncomingMessageUseCase(
        programs=programs,
        signals=Signals(fresh=False),
        plan=plan,
        conversations=AsyncMock(),
    )
    result = await duplicate.execute(
        account_id=42,
        peer_id=-100123,
        message_id=777,
        subscription_id="sub-1",
        received_at=NOW,
        payload={},
    )
    assert result is None
    plan.execute.assert_not_called()

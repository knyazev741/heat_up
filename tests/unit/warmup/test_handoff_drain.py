from unittest.mock import AsyncMock

import pytest

from ks_api.application.warmup.errors import WarmupUseCaseError
from ks_api.application.warmup.handoff import CompleteWarmupHandoffDrainUseCase
from ks_api.application.warmup.programs import CompleteWarmupHandoffUseCase
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import WarmupHandoffState

from .helpers import NOW, make_program


class Handoffs:
    def __init__(self, handoff) -> None:
        self.handoff = handoff

    async def get_or_raise(self, handoff_uuid: str):
        return self.handoff

    async def update_state(self, handoff_uuid: str, state, *, error=None) -> None:
        self.handoff = self.handoff.model_copy(update={"state": state, "error": error})


@pytest.mark.asyncio
async def test_complete_attach_requires_draining() -> None:
    handoff = make_handoff(state=WarmupHandoffState.ATTACHING)
    use_case = CompleteWarmupHandoffUseCase(
        programs=AsyncMock(),
        domain=WarmupReadinessDomainService(),
        outbox=AsyncMock(),
        handoffs=Handoffs(handoff),
        work_assignments=AsyncMock(),
    )

    with pytest.raises(WarmupUseCaseError) as exc:
        await use_case.execute(account_id=42, handoff_uuid="handoff-1", now=NOW)

    assert exc.value.reason_code == "drain_required"


@pytest.mark.asyncio
async def test_drain_is_idempotent_and_checks_unknown() -> None:
    handoff = make_handoff(state=WarmupHandoffState.ATTACHING)
    handoffs = Handoffs(handoff)
    programs = AsyncMock()
    programs.get_or_raise = AsyncMock(return_value=make_program(unknown_open=True))

    with pytest.raises(WarmupUseCaseError) as exc:
        await CompleteWarmupHandoffDrainUseCase(programs=programs, handoffs=handoffs).execute(
            account_id=42,
            handoff_uuid="handoff-1",
        )

    assert exc.value.reason_code == "unknown_open"
    assert handoffs.handoff.state == WarmupHandoffState.ATTACHING


def make_handoff(state: WarmupHandoffState):
    from ks_core.schema.warmup import WarmupHandoff, WorkMode, WorkType

    return WarmupHandoff(
        handoff_uuid="handoff-1",
        account_id=42,
        work_id=1001,
        state=state,
        decision_id=1,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_type=WorkType.ORDER,
        work_revision=1,
        work_fence=1,
        state_before_attach=make_program().state_before_attach,
        created_at=NOW,
        updated_at=NOW,
    )

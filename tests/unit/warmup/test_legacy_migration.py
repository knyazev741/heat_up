from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from ks_api.application.warmup.assignments import WarmupWorkAssignmentService
from ks_api.application.warmup.errors import WarmupUseCaseError
from ks_api.application.warmup.programs import EnrollWarmupAccountUseCase
from ks_api.application.warmup.readiness import WarmupReadinessPolicy
from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import WarmupProgramState, WorkMode, WorkType

from .helpers import NOW, make_program


class Programs:
    def __init__(self, program) -> None:
        self.program = program

    async def get_by_account_id(self, account_id: int):
        return self.program if self.program.account_id == account_id else None

    async def get_or_raise(self, account_id: int):
        return self.program


class Outbox:
    async def create(self, **kwargs):
        return None


@pytest.mark.asyncio
async def test_enroll_legacy_creates_legacy_review_not_ready() -> None:
    programs = AsyncMock()
    programs.get_by_account_id = AsyncMock(return_value=None)
    programs.create = AsyncMock(side_effect=lambda program: program)
    outbox = Outbox()
    generator = BehaviorInstanceGenerator(seed_factory=lambda: 123, id_factory=lambda: "legacy-behavior")
    use_case = EnrollWarmupAccountUseCase(
        programs=programs,
        domain=WarmupReadinessDomainService(),
        outbox=outbox,
        behavior_generator=generator,
        behavior_profiles=AsyncMock(),
    )

    @asynccontextmanager
    async def noop():
        yield

    original = __import__("ks_api.application.warmup.programs", fromlist=["unit_of_work"]).unit_of_work
    module = __import__("ks_api.application.warmup.programs", fromlist=["unit_of_work"])
    module.unit_of_work = noop
    try:
        created = await use_case.execute(account_id=42, legacy=True)
    finally:
        module.unit_of_work = original

    assert created.state == WarmupProgramState.LEGACY_REVIEW
    assert created.behavior_id == "legacy-behavior"


@pytest.mark.asyncio
async def test_legacy_permission_is_explicit_not_implicit_ready() -> None:
    program = make_program(state=WarmupProgramState.LEGACY_REVIEW)
    programs = AsyncMock()
    programs.get_by_account_id = AsyncMock(return_value=program)

    assert await WarmupReadinessPolicy(programs=programs, enforce=True, legacy_permission=True).is_eligible(42)
    assert not await WarmupReadinessPolicy(programs=programs, enforce=True, legacy_permission=False).is_eligible(42)


@pytest.mark.asyncio
async def test_legacy_permission_skips_attach_instead_of_faking_ready() -> None:
    program = make_program(state=WarmupProgramState.LEGACY_REVIEW, decision=None)
    service = WarmupWorkAssignmentService(
        programs=Programs(program),
        domain=WarmupReadinessDomainService(),
        handoffs=AsyncMock(),
        work_assignments=AsyncMock(),
        outbox=Outbox(),
        legacy_permission=True,
    )

    result = await service.attach(
        account_id=42,
        work_id=1001,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.EXCLUSIVE,
        required=True,
        now=NOW,
    )

    assert result is None


@pytest.mark.asyncio
async def test_legacy_without_permission_cannot_attach() -> None:
    program = make_program(state=WarmupProgramState.LEGACY_REVIEW, decision=None)
    service = WarmupWorkAssignmentService(
        programs=Programs(program),
        domain=WarmupReadinessDomainService(),
        handoffs=AsyncMock(),
        work_assignments=AsyncMock(),
        outbox=Outbox(),
        legacy_permission=False,
    )

    with pytest.raises(WarmupUseCaseError) as exc:
        await service.attach(
            account_id=42,
            work_id=1001,
            work_type=WorkType.ORDER,
            work_mode=WorkMode.EXCLUSIVE,
            required=True,
            now=NOW,
        )

    assert exc.value.reason_code == "decision_missing"

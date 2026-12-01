from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from ks_api.application.accounts.handle_account_incident import HandleAccountIncidentUseCase
from ks_api.application.warmup.incidents import WarmupIncidentService
from ks_api.domain.accounts.account_incident_classifier import AccountIncidentClassifier
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import WarmupCloseCause, WarmupProgramState

from .helpers import make_program


class Programs:
    def __init__(self, program) -> None:
        self.program = program
        self.save_calls = 0

    async def get_by_account_id(self, account_id: int):
        return self.program if account_id == self.program.account_id else None

    async def save(self, program, *, expected_state_version: int):
        self.save_calls += 1
        self.program = program.model_copy(update={"state_version": expected_state_version + 1})
        return self.program


class Outbox:
    def __init__(self) -> None:
        self.events = []

    async def create(self, **event):
        self.events.append(event)


@pytest.fixture
def no_transaction(monkeypatch):
    @asynccontextmanager
    async def noop():
        yield

    monkeypatch.setattr("ks_api.application.warmup.incidents.unit_of_work", noop)


@pytest.mark.asyncio
async def test_frozen_puts_warmup_program_into_incident_hold(no_transaction) -> None:
    programs = Programs(make_program())
    outbox = Outbox()
    service = WarmupIncidentService(programs=programs, domain=WarmupReadinessDomainService(), outbox=outbox)

    updated = await service.apply(account_id=42, kind="frozen")

    assert updated.state == WarmupProgramState.INCIDENT_HOLD
    assert outbox.events[0]["event_type"] == "warmup.incident.frozen"


@pytest.mark.asyncio
async def test_deleted_closes_warmup_program_and_repeated_frozen_is_idempotent(no_transaction) -> None:
    programs = Programs(make_program())
    service = WarmupIncidentService(programs=programs, domain=WarmupReadinessDomainService(), outbox=Outbox())

    await service.apply(account_id=42, kind="frozen")
    calls = programs.save_calls
    await service.apply(account_id=42, kind="frozen")
    assert programs.save_calls == calls

    deleted = await service.apply(account_id=42, kind="deleted")
    assert deleted.state == WarmupProgramState.CLOSED
    assert deleted.close_cause == WarmupCloseCause.DELETED


@pytest.mark.asyncio
async def test_incident_without_active_order_still_updates_warmup_program() -> None:
    warmup_incidents = AsyncMock()
    order_repo = AsyncMock()
    order_repo.get_active_by_assigned_account = AsyncMock(return_value=None)
    reader = AsyncMock()
    reader.get_snapshot = AsyncMock(
        return_value=SimpleNamespace(
            status="active",
            frozen=True,
            frozen_until=None,
            freeze_appeal_url=None,
            spamblock_type=None,
            deleted_at=None,
        )
    )
    use_case = HandleAccountIncidentUseCase(
        reader=reader,
        classifier=AccountIncidentClassifier(),
        order_repo=order_repo,
        domain=AsyncMock(),
        audit=AsyncMock(),
        notifications=AsyncMock(),
        notifier=AsyncMock(),
        lifecycle=AsyncMock(),
        warmup_incidents=warmup_incidents,
    )

    await use_case.execute(account_id=42, source="test", reason="ACCOUNT_FROZEN")

    warmup_incidents.apply.assert_awaited_once_with(account_id=42, kind="frozen")

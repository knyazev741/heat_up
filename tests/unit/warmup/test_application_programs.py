from contextlib import asynccontextmanager

import pytest

from ks_api.application.warmup.handoff import CompleteWarmupHandoffDrainUseCase
from ks_api.application.warmup.programs import (
    BeginWarmupHandoffUseCase,
    CompleteWarmupHandoffUseCase,
    DetachWarmupWorkUseCase,
    EnrollWarmupAccountUseCase,
    EvaluateWarmupReadinessUseCase,
    PauseWarmupOrderUseCase,
    RecoverWarmupIncidentUseCase,
)
from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_api.domain.warmup.errors import WarmupProgramNotFoundError
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import WarmupHandoffState, WorkMode, WorkType

from .helpers import NOW


class InMemoryPrograms:
    def __init__(self) -> None:
        self.rows = {}

    async def get_by_account_id(self, account_id: int):
        return self.rows.get(account_id)

    async def get_or_raise(self, account_id: int):
        row = self.rows.get(account_id)
        if row is None:
            raise WarmupProgramNotFoundError("program_not_found", account_id=account_id)
        return row

    async def create(self, program):
        self.rows[program.account_id] = program
        return program

    async def save(self, program, *, expected_state_version: int):
        current = self.rows[program.account_id]
        assert current.state_version == expected_state_version
        updated = program.model_copy(update={"state_version": expected_state_version + 1})
        self.rows[program.account_id] = updated
        return updated


class FakeOutbox:
    def __init__(self) -> None:
        self.events = []

    async def create(self, **event) -> None:
        self.events.append(event)


class FakeDecisions:
    def __init__(self) -> None:
        self.rows = []

    async def create(self, *, account_id: int, decision):
        self.rows.append((account_id, decision))
        return decision


class FakeHandoffs:
    def __init__(self) -> None:
        self.rows = {}

    async def create(self, handoff):
        self.rows[handoff.handoff_uuid] = handoff
        return handoff

    async def update_state(self, handoff_uuid: str, state, *, error=None) -> None:
        self.rows[handoff_uuid] = self.rows[handoff_uuid].model_copy(update={"state": state, "error": error})

    async def get_or_raise(self, handoff_uuid: str):
        return self.rows[handoff_uuid]


class FakeWorkAssignments:
    def __init__(self) -> None:
        self.rows = {}

    async def create(self, assignment):
        self.rows[assignment.work_id] = assignment
        return assignment

    async def detach(self, work_id: int) -> None:
        self.rows[work_id] = self.rows[work_id].model_copy(update={"active": False})


class FakeBehaviorProfiles:
    def __init__(self) -> None:
        self.rows = []

    async def create(self, instance):
        self.rows.append(instance)
        return instance


@pytest.fixture
def dependencies(monkeypatch):
    @asynccontextmanager
    async def no_transaction():
        yield

    monkeypatch.setattr("ks_api.application.warmup.programs.unit_of_work", no_transaction)
    monkeypatch.setattr("ks_api.application.warmup.handoff.unit_of_work", no_transaction)
    programs = InMemoryPrograms()
    domain = WarmupReadinessDomainService()
    return {
        "programs": programs,
        "domain": domain,
        "outbox": FakeOutbox(),
        "decisions": FakeDecisions(),
        "handoffs": FakeHandoffs(),
        "work_assignments": FakeWorkAssignments(),
        "behavior_profiles": FakeBehaviorProfiles(),
        "behavior_generator": BehaviorInstanceGenerator(seed_factory=lambda: 123, id_factory=lambda: "behavior-42"),
    }


@pytest.mark.asyncio
async def test_enroll_evaluate_attach_detach_and_pause_full_cycle(dependencies) -> None:
    programs = dependencies["programs"]
    domain = dependencies["domain"]
    outbox = dependencies["outbox"]
    enroll = EnrollWarmupAccountUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        behavior_generator=dependencies["behavior_generator"],
        behavior_profiles=dependencies["behavior_profiles"],
    )
    program = await enroll.execute(account_id=42)
    assert program.behavior_id == "behavior-42"
    assert (await enroll.execute(account_id=42)).behavior_id == program.behavior_id

    evaluate = EvaluateWarmupReadinessUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        decisions=dependencies["decisions"],
    )
    decision = await evaluate.execute(account_id=42, now=NOW)
    assert decision.program_revision == 1

    begin = BeginWarmupHandoffUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        handoffs=dependencies["handoffs"],
    )
    await begin.execute(
        account_id=42,
        work_id=1001,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.PASSIVE_SHARED,
        now=NOW,
    )
    handoff_uuid = next(iter(dependencies["handoffs"].rows))

    complete = CompleteWarmupHandoffUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        handoffs=dependencies["handoffs"],
        work_assignments=dependencies["work_assignments"],
    )
    await CompleteWarmupHandoffDrainUseCase(
        programs=programs,
        handoffs=dependencies["handoffs"],
    ).execute(account_id=42, handoff_uuid=handoff_uuid)
    attached = await complete.execute(account_id=42, handoff_uuid=handoff_uuid, now=NOW)
    assert attached.work_id == 1001
    assert attached.decision is None
    assert dependencies["handoffs"].rows[handoff_uuid].state == WarmupHandoffState.COMPLETED

    pause = PauseWarmupOrderUseCase(programs=programs, domain=domain, outbox=outbox)
    paused = await pause.execute(account_id=42, paused=True, now=NOW)
    assert paused.work_paused
    assert paused.work_mode == WorkMode.PASSIVE_SHARED

    detach = DetachWarmupWorkUseCase(
        programs=programs,
        domain=domain,
        outbox=outbox,
        work_assignments=dependencies["work_assignments"],
    )
    detached = await detach.execute(account_id=42, now=NOW)
    assert detached.behavior_id == program.behavior_id
    assert detached.work_mode == WorkMode.NO_WORK
    assert detached.last_work_type == WorkType.ORDER
    assert not dependencies["work_assignments"].rows[1001].active
    assert len(outbox.events) >= 6


@pytest.mark.asyncio
async def test_recovery_preserves_work_and_does_not_produce_ready(dependencies) -> None:
    enroll = EnrollWarmupAccountUseCase(
        programs=dependencies["programs"],
        domain=dependencies["domain"],
        outbox=dependencies["outbox"],
        behavior_generator=dependencies["behavior_generator"],
        behavior_profiles=dependencies["behavior_profiles"],
    )
    await enroll.execute(account_id=42)
    await EvaluateWarmupReadinessUseCase(
        programs=dependencies["programs"],
        domain=dependencies["domain"],
        outbox=dependencies["outbox"],
        decisions=dependencies["decisions"],
    ).execute(account_id=42, now=NOW)
    await BeginWarmupHandoffUseCase(
        programs=dependencies["programs"],
        domain=dependencies["domain"],
        outbox=dependencies["outbox"],
        handoffs=dependencies["handoffs"],
    ).execute(account_id=42, work_id=1002, work_type=WorkType.ORDER, work_mode=WorkMode.PASSIVE_SHARED, now=NOW)
    handoff_uuid = next(iter(dependencies["handoffs"].rows))
    await CompleteWarmupHandoffDrainUseCase(
        programs=dependencies["programs"],
        handoffs=dependencies["handoffs"],
    ).execute(account_id=42, handoff_uuid=handoff_uuid)
    await CompleteWarmupHandoffUseCase(
        programs=dependencies["programs"],
        domain=dependencies["domain"],
        outbox=dependencies["outbox"],
        handoffs=dependencies["handoffs"],
        work_assignments=dependencies["work_assignments"],
    ).execute(account_id=42, handoff_uuid=handoff_uuid, now=NOW)

    attached = await dependencies["programs"].get_or_raise(42)
    incident = dependencies["domain"].enter_incident_hold(attached, NOW)
    recovered_input = incident.model_copy(update={"health": incident.health.HEALTHY})
    await dependencies["programs"].create(recovered_input)

    recovered = await RecoverWarmupIncidentUseCase(
        programs=dependencies["programs"],
        domain=dependencies["domain"],
        outbox=dependencies["outbox"],
    ).execute(account_id=42, now=NOW)

    assert recovered.state.value == "baseline"
    assert recovered.decision is None
    assert recovered.work_id == 1002
    assert recovered.work_mode == WorkMode.PASSIVE_SHARED
    assert recovered.detach_count == 0

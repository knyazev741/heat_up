"""Application use cases for permanent warmup Program and WorkAssignment."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from ks_api.application.warmup.errors import WarmupUseCaseError
from warmup_sqlite import WarmupProgramRepository
from warmup_sqlite import (
    WarmupBehaviorProfileRepository,
    WarmupHandoffRepository,
    WarmupOutboxRepository,
    WarmupReadinessDecisionRepository,
    WarmupWorkAssignmentRepository,
)
from ks_api.database.uow.unit_of_work import unit_of_work
from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import (
    ReadinessDecision,
    WarmupCloseCause,
    WarmupHandoff,
    WarmupHandoffState,
    WarmupProgram,
    WarmupProgramState,
    WorkAssignment,
    WorkMode,
    WorkType,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _decision_uuid() -> int:
    return uuid.uuid4().int & ((1 << 63) - 1)


class WarmupProgramUseCaseBase:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
    ) -> None:
        self._programs = programs
        self._domain = domain
        self._outbox = outbox

    async def _save(self, program: WarmupProgram) -> WarmupProgram:
        return await self._programs.save(program, expected_state_version=program.state_version)

    async def _event(self, program: WarmupProgram, event_type: str, dedup_key: str) -> None:
        await self._outbox.create(
            aggregate_id=str(program.account_id),
            revision=program.state_version,
            event_type=event_type,
            payload={"account_id": program.account_id, "state": program.state.value, "work_fence": program.work_fence},
            dedup_key=dedup_key,
        )


class EnrollWarmupAccountUseCase(WarmupProgramUseCaseBase):
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
        behavior_generator: BehaviorInstanceGenerator,
        behavior_profiles: WarmupBehaviorProfileRepository,
    ) -> None:
        super().__init__(programs=programs, domain=domain, outbox=outbox)
        self._behavior_generator = behavior_generator
        self._behavior_profiles = behavior_profiles

    async def execute(self, *, account_id: int, legacy: bool = False) -> WarmupProgram:
        if account_id <= 0:
            raise WarmupUseCaseError("invalid_account_id", account_id=account_id)
        existing = await self._programs.get_by_account_id(account_id)
        if existing is not None:
            return existing
        behavior = self._behavior_generator.generate_cohort(1)[0]
        program = WarmupProgram(
            account_id=account_id,
            state=WarmupProgramState.LEGACY_REVIEW if legacy else WarmupProgramState.WARMING,
            behavior_id=behavior.behavior_id,
            original_behavior_id=behavior.behavior_id,
        )
        async with unit_of_work():
            existing = await self._programs.get_by_account_id(account_id)
            if existing is not None:
                return existing
            await self._behavior_profiles.create(behavior)
            created = await self._programs.create(program)
            await self._event(created, "warmup.program.enrolled", f"warmup:enrolled:{account_id}")
            return created


class EvaluateWarmupReadinessUseCase(WarmupProgramUseCaseBase):
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
        decisions: WarmupReadinessDecisionRepository,
    ) -> None:
        super().__init__(programs=programs, domain=domain, outbox=outbox)
        self._decisions = decisions

    async def execute(self, *, account_id: int, now: datetime | None = None) -> ReadinessDecision:
        current = now or _now()
        program = await self._programs.get_or_raise(account_id)
        decision = self._domain.evaluate(
            decision_id=_decision_uuid(),
            program_revision=program.program_revision,
            evidence_revision=program.evidence_revision,
            health=program.health,
            manual_hold=program.manual_hold,
            evidence_fresh=program.evidence_fresh,
            unknown_open=program.unknown_open,
            close_cause=program.close_cause,
            now=current,
        )
        async with unit_of_work():
            await self._decisions.create(account_id=account_id, decision=decision)
            program.decision = decision
            saved = await self._save(program)
            await self._event(saved, "warmup.readiness.evaluated", f"warmup:readiness:{decision.decision_id}")
            return decision


class BeginWarmupHandoffUseCase(WarmupProgramUseCaseBase):
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
        handoffs: WarmupHandoffRepository,
    ) -> None:
        super().__init__(programs=programs, domain=domain, outbox=outbox)
        self._handoffs = handoffs

    async def execute(
        self,
        *,
        account_id: int,
        work_id: int,
        work_type: WorkType,
        work_mode: WorkMode,
        now: datetime | None = None,
    ) -> WarmupProgram:
        current = now or _now()
        program = await self._programs.get_or_raise(account_id)
        decision = program.decision
        if decision is None:
            raise WarmupUseCaseError("decision_missing", account_id=account_id)
        async with unit_of_work():
            updated = self._domain.begin_attach(
                program,
                work_type=work_type,
                work_mode=work_mode,
                work_id=work_id,
                now=current,
            )
            handoff = WarmupHandoff(
                handoff_uuid=str(uuid.uuid4()),
                account_id=account_id,
                work_id=work_id,
                state=WarmupHandoffState.ATTACHING,
                decision_id=decision.decision_id,
                work_mode=work_mode,
                work_type=work_type,
                work_revision=updated.work_revision,
                work_fence=updated.work_fence,
                state_before_attach=updated.state_before_attach,
                created_at=current,
                updated_at=current,
            )
            saved = await self._save(updated)
            await self._handoffs.create(handoff)
            await self._event(saved, "warmup.handoff.started", f"warmup:handoff:{handoff.handoff_uuid}")
            return saved


class CompleteWarmupHandoffUseCase(WarmupProgramUseCaseBase):
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
        handoffs: WarmupHandoffRepository,
        work_assignments: WarmupWorkAssignmentRepository,
    ) -> None:
        super().__init__(programs=programs, domain=domain, outbox=outbox)
        self._handoffs = handoffs
        self._work_assignments = work_assignments

    async def execute(self, *, account_id: int, handoff_uuid: str, now: datetime | None = None) -> WarmupProgram:
        current = now or _now()
        program = await self._programs.get_or_raise(account_id)
        handoff = await self._handoffs.get_or_raise(handoff_uuid)
        if handoff.state != WarmupHandoffState.DRAINING:
            raise WarmupUseCaseError("drain_required", handoff_uuid=handoff_uuid)
        async with unit_of_work():
            attached = self._domain.complete_attach(program, current)
            saved = await self._save(attached)
            await self._handoffs.update_state(handoff_uuid, WarmupHandoffState.COMPLETED)
            if saved.work_id is None or saved.work_type is None or saved.work_mode is None:
                raise WarmupUseCaseError("work_assignment_missing", account_id=account_id)
            await self._work_assignments.create(
                WorkAssignment(
                    work_id=saved.work_id,
                    account_id=account_id,
                    work_type=saved.work_type,
                    mode=saved.work_mode,
                    revision=saved.work_revision,
                    work_fence=saved.work_fence,
                )
            )
            await self._event(saved, "warmup.handoff.completed", f"warmup:handoff:{handoff_uuid}:completed")
            return saved


class DetachWarmupWorkUseCase(WarmupProgramUseCaseBase):
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
        work_assignments: WarmupWorkAssignmentRepository,
    ) -> None:
        super().__init__(programs=programs, domain=domain, outbox=outbox)
        self._work_assignments = work_assignments

    async def execute(self, *, account_id: int, now: datetime | None = None) -> WarmupProgram:
        current = now or _now()
        program = await self._programs.get_or_raise(account_id)
        if program.work_id is None:
            raise WarmupUseCaseError("work_assignment_missing", account_id=account_id)
        async with unit_of_work():
            detached = self._domain.detach_work(program, current)
            saved = await self._save(detached)
            await self._work_assignments.detach(program.work_id)
            await self._event(
                saved, "warmup.work.detached", f"warmup:detach:{account_id}:{program.work_id}:{saved.work_fence}"
            )
            return saved


class PauseWarmupOrderUseCase(WarmupProgramUseCaseBase):
    async def execute(self, *, account_id: int, paused: bool, now: datetime | None = None) -> WarmupProgram:
        program = await self._programs.get_or_raise(account_id)
        async with unit_of_work():
            updated = self._domain.pause_order(program, paused=paused, now=now or _now())
            saved = await self._save(updated)
            await self._event(
                saved,
                "warmup.order.paused" if paused else "warmup.order.resumed",
                f"warmup:pause:{account_id}:{saved.state_version}",
            )
            return saved


class RecoverWarmupIncidentUseCase(WarmupProgramUseCaseBase):
    async def execute(self, *, account_id: int, now: datetime | None = None) -> WarmupProgram:
        program = await self._programs.get_or_raise(account_id)
        async with unit_of_work():
            recovered = self._domain.recover_to_baseline(program, now or _now())
            saved = await self._save(recovered)
            await self._event(saved, "warmup.incident.recovered", f"warmup:recover:{account_id}:{saved.state_version}")
            return saved


class CloseWarmupProgramUseCase(WarmupProgramUseCaseBase):
    async def execute(self, *, account_id: int, cause: WarmupCloseCause, now: datetime | None = None) -> WarmupProgram:
        program = await self._programs.get_or_raise(account_id)
        async with unit_of_work():
            closed = self._domain.close(program, cause, now or _now())
            saved = await self._save(closed)
            await self._event(saved, "warmup.program.closed", f"warmup:close:{account_id}:{cause.value}")
            return saved

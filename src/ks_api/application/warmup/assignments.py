"""Shared application service for atomic WorkAssignment attach/detach."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from ks_api.application.warmup.errors import WarmupUseCaseError
from ks_api.application.warmup.handoff import CompleteWarmupHandoffDrainUseCase
from warmup_sqlite import WarmupActionRepository, WarmupEpisodeRepository, WarmupProgramRepository
from warmup_sqlite import (
    WarmupHandoffRepository,
    WarmupOutboxRepository,
    WarmupWorkAssignmentRepository,
)
from ks_api.database.uow.unit_of_work import unit_of_work
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import (
    WarmupHandoff,
    WarmupHandoffState,
    WarmupProgram,
    WarmupProgramState,
    WorkAssignment,
    WorkMode,
    WorkType,
)


class WarmupWorkAssignmentService:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        handoffs: WarmupHandoffRepository,
        work_assignments: WarmupWorkAssignmentRepository,
        outbox: WarmupOutboxRepository,
        legacy_permission: bool = False,
        actions: WarmupActionRepository | None = None,
        episodes: WarmupEpisodeRepository | None = None,
    ) -> None:
        self._programs = programs
        self._domain = domain
        self._handoffs = handoffs
        self._work_assignments = work_assignments
        self._outbox = outbox
        self._legacy_permission = legacy_permission
        self._actions = actions
        self._episodes = episodes

    async def attach(
        self,
        *,
        account_id: int,
        work_id: int,
        work_type: WorkType,
        work_mode: WorkMode,
        required: bool = False,
        now: datetime | None = None,
    ) -> WarmupProgram | None:
        current = now or datetime.now(UTC)
        program = await self._programs.get_by_account_id(account_id)
        if program is None and not required:
            return None
        if program is None:
            program = await self._programs.get_or_raise(account_id)
        if program.state == WarmupProgramState.LEGACY_REVIEW and self._legacy_permission:
            return None
        decision = program.decision
        if decision is None:
            raise WarmupUseCaseError("decision_missing", account_id=account_id)
        handoff = WarmupHandoff(
            handoff_uuid=str(uuid.uuid4()),
            account_id=account_id,
            work_id=work_id,
            state=WarmupHandoffState.ATTACHING,
            decision_id=decision.decision_id,
            work_mode=work_mode,
            work_type=work_type,
            work_revision=program.work_revision + 1,
            work_fence=program.work_fence + 1,
            state_before_attach=program.state_before_attach,
            created_at=current,
            updated_at=current,
        )
        async with unit_of_work():
            attaching = self._domain.begin_attach(
                program,
                work_type=work_type,
                work_mode=work_mode,
                work_id=work_id,
                now=current,
            )
            handoff = handoff.model_copy(update={"state_before_attach": attaching.state_before_attach})
            attaching = await self._programs.save(attaching, expected_state_version=attaching.state_version)
            await self._handoffs.create(handoff)
            await CompleteWarmupHandoffDrainUseCase(
                programs=self._programs,
                handoffs=self._handoffs,
                actions=self._actions,
                episodes=self._episodes,
            ).execute(account_id=account_id, handoff_uuid=handoff.handoff_uuid)
            attached = self._domain.complete_attach(attaching, current)
            saved = await self._programs.save(attached, expected_state_version=attached.state_version)
            if saved.work_id is None:
                raise WarmupUseCaseError("work_assignment_missing", account_id=account_id)
            await self._work_assignments.create(
                WorkAssignment(
                    work_id=work_id,
                    account_id=account_id,
                    work_type=work_type,
                    mode=work_mode,
                    revision=saved.work_revision,
                    work_fence=saved.work_fence,
                )
            )
            await self._outbox.create(
                aggregate_id=str(account_id),
                revision=saved.state_version,
                event_type="warmup.work.attached",
                payload={"account_id": account_id, "work_id": work_id, "work_mode": work_mode.value},
                dedup_key=f"warmup:attach:{handoff.handoff_uuid}",
            )
            return saved

    async def detach(self, *, account_id: int, now: datetime | None = None) -> WarmupProgram:
        current = now or datetime.now(UTC)
        program = await self._programs.get_or_raise(account_id)
        if program.work_id is None:
            raise WarmupUseCaseError("work_assignment_missing", account_id=account_id)
        async with unit_of_work():
            detached = self._domain.detach_work(program, current)
            saved = await self._programs.save(detached, expected_state_version=detached.state_version)
            await self._work_assignments.detach(program.work_id)
            await self._outbox.create(
                aggregate_id=str(account_id),
                revision=saved.state_version,
                event_type="warmup.work.detached",
                payload={"account_id": account_id, "work_id": program.work_id},
                dedup_key=f"warmup:detach:{account_id}:{program.work_id}:{saved.work_fence}",
            )
            return saved

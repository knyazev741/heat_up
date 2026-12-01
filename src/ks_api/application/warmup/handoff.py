"""Explicit Handoff drain before WorkAssignment commit."""

from __future__ import annotations

from ks_api.application.warmup.errors import WarmupUseCaseError
from warmup_sqlite import WarmupActionRepository, WarmupEpisodeRepository, WarmupProgramRepository
from warmup_sqlite import WarmupHandoffRepository
from ks_core.schema.warmup import WarmupActionClass, WarmupActionOutcome, WarmupActionState, WarmupEpisodeState
from ks_api.database.uow.unit_of_work import unit_of_work
from ks_core.schema.warmup import WarmupHandoff, WarmupHandoffState, WorkMode


class CompleteWarmupHandoffDrainUseCase:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        handoffs: WarmupHandoffRepository,
        actions: WarmupActionRepository | None = None,
        episodes: WarmupEpisodeRepository | None = None,
    ) -> None:
        self._programs = programs
        self._handoffs = handoffs
        self._actions = actions
        self._episodes = episodes

    async def execute(self, *, account_id: int, handoff_uuid: str) -> WarmupHandoff:
        handoff = await self._handoffs.get_or_raise(handoff_uuid)
        if handoff.account_id != account_id:
            raise WarmupUseCaseError("handoff_account_mismatch", account_id=account_id)
        if handoff.state == WarmupHandoffState.DRAINING:
            return handoff
        if handoff.state != WarmupHandoffState.ATTACHING:
            raise WarmupUseCaseError("drain_required", handoff_uuid=handoff_uuid)
        program = await self._programs.get_or_raise(account_id)
        if program.incompatible_open and self._actions is None:
            raise WarmupUseCaseError("incompatible_open", account_id=account_id)
        if program.unknown_open and self._actions is None:
            raise WarmupUseCaseError("unknown_open", account_id=account_id)
        if self._actions is not None:
            open_actions = await self._actions.list_open(account_id)
            if any(action.outcome == WarmupActionOutcome.UNKNOWN for action in open_actions):
                program.unknown_open = True
                program.incompatible_open = True
                await self._programs.save(program, expected_state_version=program.state_version)
                raise WarmupUseCaseError("unknown_open", account_id=account_id)
            if any(action.state == WarmupActionState.SUBMITTED for action in open_actions):
                program.incompatible_open = True
                await self._programs.save(program, expected_state_version=program.state_version)
                raise WarmupUseCaseError("incompatible_open", account_id=account_id)
            compatible_reads = {
                WarmupActionClass.BG_READ,
                WarmupActionClass.BG_READ_MARK,
            } if handoff.work_mode == WorkMode.PASSIVE_SHARED else set()
            await self._actions.cancel_reserved(
                account_id=account_id,
                reason="work_attach",
                excluded_action_classes=compatible_reads,
            )
            if self._episodes is not None:
                for episode in await self._episodes.list_open(account_id):
                    if episode.account_id != account_id:
                        continue
                    if handoff.work_mode == WorkMode.PASSIVE_SHARED and episode.goal in {
                        "read_updates", "evaluate_target", "research_topic", "shared_read", "rest", "maintain_ready"
                    }:
                        episode.work_fence = handoff.work_fence
                        episode.updated_at = handoff.updated_at
                        await self._episodes.transition(episode, expected_state=episode.state)
                    else:
                        previous_state = episode.state
                        episode.state = WarmupEpisodeState.ABORTED
                        episode.reason = "work_attach"
                        await self._episodes.transition(episode, expected_state=previous_state)
            if program.incompatible_open or program.unknown_open:
                program.incompatible_open = False
                program.unknown_open = False
                await self._programs.save(program, expected_state_version=program.state_version)
        async with unit_of_work():
            await self._handoffs.update_state(handoff_uuid, WarmupHandoffState.DRAINING)
            return await self._handoffs.get_or_raise(handoff_uuid)

"""Reconcile UNKNOWN actions using the same request/task identity."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.application.warmup.errors import WarmupUseCaseError
from warmup_sqlite import WarmupActionRepository, WarmupProgramRepository
from ks_core.schema.warmup import WarmupAction, WarmupActionOutcome


class ListUnknownWarmupActionsQuery:
    def __init__(self, *, actions: WarmupActionRepository) -> None:
        self._actions = actions

    async def execute(self, *, now: datetime, limit: int) -> list[WarmupAction]:
        if limit <= 0 or limit > 100:
            raise WarmupUseCaseError("invalid_unknown_limit", limit=limit)
        return await self._actions.list_unknown(now=now, limit=limit)


class ReconcileWarmupUnknownActionUseCase:
    def __init__(self, *, actions: WarmupActionRepository, programs: WarmupProgramRepository | None = None) -> None:
        self._actions = actions
        self._programs = programs

    async def execute(
        self,
        *,
        request_id: str,
        ks_go_task_uuid: str | None,
        outcome: WarmupActionOutcome,
        result: dict | None,
        task_error: dict | None,
        completed_at: datetime | None = None,
    ) -> WarmupAction:
        if outcome not in {WarmupActionOutcome.RECONCILED_SUCCESS, WarmupActionOutcome.RECONCILED_FAILED}:
            raise WarmupUseCaseError("reconcile_outcome_required", request_id=request_id)
        action = await self._actions.get_or_raise(request_id)
        if action.ks_go_task_uuid and action.ks_go_task_uuid != ks_go_task_uuid:
            raise WarmupUseCaseError("reconcile_identity_mismatch", request_id=request_id)
        if action.outcome != WarmupActionOutcome.UNKNOWN:
            raise WarmupUseCaseError("reconcile_requires_unknown", request_id=request_id)
        action.outcome = outcome
        action.result = result
        action.task_error = task_error
        action.completed_at = completed_at
        action.state = (
            action.state.SUCCEEDED if outcome == WarmupActionOutcome.RECONCILED_SUCCESS else action.state.FAILED
        )
        saved = await self._actions.apply_outcome(action)
        if self._programs is not None:
            program = await self._programs.get_or_raise(saved.account_id)
            remaining_unknown = await self._actions.list_unknown(now=datetime.now(UTC), limit=100)
            program.unknown_open = bool(remaining_unknown)
            await self._programs.save(program, expected_state_version=program.state_version)
        return saved

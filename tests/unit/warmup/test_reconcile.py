from datetime import UTC, datetime

import pytest

from ks_api.application.warmup.errors import WarmupUseCaseError
from ks_api.application.warmup.reconcile import ReconcileWarmupUnknownActionUseCase
from ks_core.schema.warmup import WarmupActionOutcome, WarmupActionState


class Action:
    def __init__(self, outcome: WarmupActionOutcome = WarmupActionOutcome.UNKNOWN) -> None:
        self.outcome = outcome
        self.state = WarmupActionState.UNKNOWN
        self.ks_go_task_uuid = "task-1"
        self.result = None
        self.task_error = None
        self.completed_at = None


class Actions:
    def __init__(self, action: Action) -> None:
        self.action = action

    async def get_or_raise(self, request_id: str) -> Action:
        return self.action

    async def apply_outcome(self, action: Action) -> Action:
        self.action = action
        return action


@pytest.mark.asyncio
async def test_reconcile_requires_same_task_identity() -> None:
    use_case = ReconcileWarmupUnknownActionUseCase(actions=Actions(Action()))

    with pytest.raises(WarmupUseCaseError) as exc:
        await use_case.execute(
            request_id="req-1",
            ks_go_task_uuid="other-task",
            outcome=WarmupActionOutcome.RECONCILED_SUCCESS,
            result={},
            task_error=None,
        )

    assert exc.value.reason_code == "reconcile_identity_mismatch"


@pytest.mark.asyncio
async def test_reconcile_success_changes_unknown_without_new_intent() -> None:
    action = Action()
    use_case = ReconcileWarmupUnknownActionUseCase(actions=Actions(action))

    updated = await use_case.execute(
        request_id="req-1",
        ks_go_task_uuid="task-1",
        outcome=WarmupActionOutcome.RECONCILED_SUCCESS,
        result={"message_id": 1},
        task_error=None,
        completed_at=datetime.now(UTC),
    )

    assert updated.outcome == WarmupActionOutcome.RECONCILED_SUCCESS
    assert updated.state == WarmupActionState.SUCCEEDED


@pytest.mark.asyncio
async def test_reconcile_rejects_non_unknown_or_non_reconciled_outcome() -> None:
    use_case = ReconcileWarmupUnknownActionUseCase(actions=Actions(Action(WarmupActionOutcome.SUCCEEDED)))

    with pytest.raises(WarmupUseCaseError) as exc:
        await use_case.execute(
            request_id="req-1",
            ks_go_task_uuid="task-1",
            outcome=WarmupActionOutcome.SUCCEEDED,
            result=None,
            task_error=None,
        )

    assert exc.value.reason_code == "reconcile_outcome_required"

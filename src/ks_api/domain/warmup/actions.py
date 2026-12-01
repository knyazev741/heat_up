"""Immutable warmup Action intent and UNKNOWN reconciliation rules."""

from __future__ import annotations

from dataclasses import dataclass, replace

from ks_api.domain.warmup.errors import WarmupTransitionError
from ks_core.schema.warmup import WarmupActionClass, WarmupActionOrigin, WarmupActionOutcome


@dataclass(frozen=True)
class WarmupActionIntent:
    request_id: str
    origin: WarmupActionOrigin
    action_class: WarmupActionClass
    task_id: str | None = None
    submit_count: int = 0
    outcome: WarmupActionOutcome = WarmupActionOutcome.NO_OUTCOME
    fresh: bool = True


class ActionIntentDomainService:
    def new_intent(self, current: WarmupActionIntent, *, request_id: str) -> WarmupActionIntent:
        if current.outcome == WarmupActionOutcome.UNKNOWN:
            raise WarmupTransitionError("unknown_open", request_id=request_id)
        if not current.fresh:
            raise WarmupTransitionError("stale_background_snapshot", request_id=request_id)
        return WarmupActionIntent(request_id=request_id, origin=current.origin, action_class=current.action_class)

    def submit(self, current: WarmupActionIntent) -> WarmupActionIntent:
        if not current.fresh:
            raise WarmupTransitionError("stale_background_snapshot", request_id=current.request_id)
        if current.submit_count != 0:
            raise WarmupTransitionError("duplicate_intent", request_id=current.request_id)
        return replace(current, task_id=current.request_id, submit_count=1)

    def lose_outcome(self, current: WarmupActionIntent) -> WarmupActionIntent:
        if current.submit_count != 1:
            raise WarmupTransitionError("unknown_requires_single_submit", request_id=current.request_id)
        return replace(current, outcome=WarmupActionOutcome.UNKNOWN)

    def reject_new_intent_while_unknown(self, current: WarmupActionIntent) -> WarmupActionIntent:
        if current.outcome != WarmupActionOutcome.UNKNOWN:
            raise WarmupTransitionError("unknown_required_for_rejection", request_id=current.request_id)
        return current

    def reconcile(
        self, current: WarmupActionIntent, *, evidence_request_id: str, evidence_task_id: str, success: bool
    ) -> WarmupActionIntent:
        if current.outcome != WarmupActionOutcome.UNKNOWN:
            raise WarmupTransitionError("reconcile_requires_unknown", request_id=current.request_id)
        if evidence_request_id != current.request_id or evidence_task_id != current.task_id:
            raise WarmupTransitionError("reconcile_identity_mismatch", request_id=current.request_id)
        return replace(
            current,
            outcome=WarmupActionOutcome.RECONCILED_SUCCESS if success else WarmupActionOutcome.RECONCILED_FAILED,
        )

    def yield_pending(self, current: WarmupActionIntent) -> WarmupActionIntent:
        if current.submit_count != 0:
            raise WarmupTransitionError("yield_requires_unsubmitted_intent", request_id=current.request_id)
        return replace(current, outcome=WarmupActionOutcome.YIELDED, fresh=False)

    def refresh(self, current: WarmupActionIntent) -> WarmupActionIntent:
        if current.outcome != WarmupActionOutcome.YIELDED:
            raise WarmupTransitionError("refresh_requires_yielded", request_id=current.request_id)
        return replace(current, outcome=WarmupActionOutcome.NO_OUTCOME, fresh=True)

import pytest

from ks_api.domain.warmup.actions import ActionIntentDomainService, WarmupActionIntent
from ks_api.domain.warmup.errors import WarmupTransitionError
from ks_core.schema.warmup import WarmupActionClass, WarmupActionOrigin, WarmupActionOutcome


def intent() -> WarmupActionIntent:
    return WarmupActionIntent(request_id="req-1", origin=WarmupActionOrigin.WARMUP_SHARED, action_class=WarmupActionClass.BG_POST_COMMENT)


def test_unknown_blocks_new_intent_and_reconcile_requires_matching_identity() -> None:
    service = ActionIntentDomainService()
    submitted = service.submit(intent())
    unknown = service.lose_outcome(submitted)

    with pytest.raises(WarmupTransitionError) as exc:
        service.new_intent(unknown, request_id="req-2")
    assert exc.value.reason_code == "unknown_open"

    with pytest.raises(WarmupTransitionError) as exc:
        service.reconcile(unknown, evidence_request_id="other", evidence_task_id="req-1", success=True)
    assert exc.value.reason_code == "reconcile_identity_mismatch"

    resolved = service.reconcile(unknown, evidence_request_id="req-1", evidence_task_id="req-1", success=True)
    assert resolved.outcome == WarmupActionOutcome.RECONCILED_SUCCESS


def test_yield_requires_fresh_refresh_and_new_request_id() -> None:
    service = ActionIntentDomainService()
    pending = intent()
    yielded = service.yield_pending(pending)
    refreshed = service.refresh(yielded)
    new = service.new_intent(refreshed, request_id="req-2")

    assert yielded.outcome == WarmupActionOutcome.YIELDED
    assert not yielded.fresh
    assert refreshed.fresh
    assert new.request_id == "req-2"
    assert new.submit_count == 0


def test_duplicate_submit_is_rejected() -> None:
    service = ActionIntentDomainService()

    with pytest.raises(WarmupTransitionError) as exc:
        service.submit(service.submit(intent()))
    assert exc.value.reason_code == "duplicate_intent"

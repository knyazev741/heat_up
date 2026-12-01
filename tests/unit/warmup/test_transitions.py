import pytest

from ks_api.domain.warmup.errors import WarmupTransitionError
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import (
    ReadinessDecisionKind,
    WarmupCloseCause,
    WarmupHealth,
    WarmupPreviousState,
    WarmupProgramState,
    WorkMode,
    WorkType,
)

from .helpers import NOW, make_decision, make_program


def attached_order(**overrides):
    return make_program(
        state=WarmupProgramState.ATTACHED,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_type=WorkType.ORDER,
        last_work_type=WorkType.ORDER,
        decision=None,
        **overrides,
    )


def test_order_detach_preserves_program_and_behavior_without_closing() -> None:
    service = WarmupReadinessDomainService()

    detached = service.detach_work(attached_order(), NOW)

    assert detached.state == WarmupProgramState.WARMING
    assert detached.work_mode == WorkMode.NO_WORK
    assert detached.last_work_type == WorkType.ORDER
    assert detached.behavior_id == detached.original_behavior_id
    assert detached.detach_count == 1
    assert detached.close_cause == WarmupCloseCause.NO_CLOSE


def test_abort_restores_previous_ready_only_with_valid_decision() -> None:
    service = WarmupReadinessDomainService()
    attaching = make_program(
        state=WarmupProgramState.ATTACHING,
        state_before_attach=WarmupPreviousState.READY,
        work_mode=WorkMode.EXCLUSIVE,
        work_type=WorkType.ORDER,
    )

    aborted = service.abort_attach(attaching, NOW)
    assert aborted.state == WarmupProgramState.READY
    assert aborted.decision is not None

    attaching.decision = make_decision(kind=ReadinessDecisionKind.EXPIRED)
    fallback = service.abort_attach(attaching, NOW)
    assert fallback.state == WarmupProgramState.WARMING
    assert fallback.decision is None


def test_future_shared_requires_explicit_capability() -> None:
    service = WarmupReadinessDomainService()

    with pytest.raises(WarmupTransitionError) as exc:
        service.begin_attach(
            make_program(future_shared_allowed=False),
            work_type=WorkType.FUTURE_WORK,
            work_mode=WorkMode.PASSIVE_SHARED,
            work_id=1003,
            now=NOW,
        )

    assert exc.value.reason_code == "future_shared_not_allowed"


def test_order_pause_preserves_attached_mode() -> None:
    service = WarmupReadinessDomainService()
    program = service.pause_order(attached_order(), paused=True, now=NOW)

    assert program.state == WarmupProgramState.ATTACHED
    assert program.work_paused
    assert program.work_mode == WorkMode.PASSIVE_SHARED


def test_incident_recovery_goes_to_baseline_without_ready_or_detach() -> None:
    service = WarmupReadinessDomainService()
    incident = service.enter_incident_hold(attached_order(), NOW)
    healthy = incident.model_copy(update={"health": WarmupHealth.HEALTHY})

    recovered = service.recover_to_baseline(healthy, NOW)

    assert recovered.state == WarmupProgramState.BASELINE
    assert recovered.decision is None
    assert recovered.work_mode == WorkMode.PASSIVE_SHARED
    assert recovered.detach_count == 0

    detached = service.finish_incident_detach(recovered, NOW)
    assert detached.state == WarmupProgramState.WARMING
    assert detached.detach_count == 1


def test_admin_close_is_explicit_and_preserves_behavior_identity() -> None:
    service = WarmupReadinessDomainService()

    closed = service.close(attached_order(), WarmupCloseCause.ADMIN, NOW)

    assert closed.state == WarmupProgramState.CLOSED
    assert closed.close_cause == WarmupCloseCause.ADMIN
    assert closed.behavior_id == closed.original_behavior_id

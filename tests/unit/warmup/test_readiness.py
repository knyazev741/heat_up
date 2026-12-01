import pytest

from ks_api.domain.warmup.errors import WarmupReadinessError
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import (
    ReadinessDecisionKind,
    WarmupCloseCause,
    WarmupHealth,
    WarmupProgramState,
    WorkMode,
    WorkType,
)

from .helpers import NOW, make_decision, make_program


def test_evaluate_rejects_terminal_health_without_producing_eligible_decision() -> None:
    service = WarmupReadinessDomainService()

    decision = service.evaluate(
        decision_id=7,
        program_revision=3,
        evidence_revision=4,
        health=WarmupHealth.DEGRADED,
        manual_hold=False,
        evidence_fresh=True,
        unknown_open=False,
        close_cause=WarmupCloseCause.NO_CLOSE,
        now=NOW,
    )

    assert decision.kind == ReadinessDecisionKind.EXPIRED
    assert "health_not_healthy" in decision.blockers


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"kind": ReadinessDecisionKind.EXPIRED}, "decision_not_eligible"),
        ({"program_revision": 2}, "decision_program_revision_mismatch"),
        ({"evidence_revision": 2}, "decision_evidence_revision_mismatch"),
    ],
)
def test_ready_rejects_stale_or_invalid_decision(overrides: dict, reason: str) -> None:
    service = WarmupReadinessDomainService()
    program = make_program(decision=make_decision(**overrides))

    with pytest.raises(WarmupReadinessError) as exc:
        service.become_ready(program, NOW)

    assert exc.value.reason_code == reason
    assert program.state == WarmupProgramState.WARMING


def test_attach_rechecks_readiness_and_consumes_decision_only_on_commit() -> None:
    readiness = WarmupReadinessDomainService()
    program = readiness.begin_attach(
        make_program(),
        work_type=WorkType.ORDER,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_id=1001,
        now=NOW,
    )

    assert program.state == WarmupProgramState.ATTACHING
    assert program.work_fence == 1
    assert program.decision is not None

    attached = readiness.complete_attach(program, NOW)

    assert attached.state == WarmupProgramState.ATTACHED
    assert attached.last_work_type == WorkType.ORDER
    assert attached.decision is None


def test_attach_rejects_terminal_health_without_changing_work_assignment() -> None:
    service = WarmupReadinessDomainService()
    program = make_program(health=WarmupHealth.DEGRADED)

    with pytest.raises(WarmupReadinessError):
        service.begin_attach(
            program,
            work_type=WorkType.ORDER,
            work_mode=WorkMode.EXCLUSIVE,
            work_id=1002,
            now=NOW,
        )

    assert program.work_mode == WorkMode.NO_WORK
    assert program.work_fence == 0

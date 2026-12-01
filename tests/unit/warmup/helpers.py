from datetime import UTC, datetime, timedelta

from ks_core.schema.warmup import (
    ReadinessDecision,
    ReadinessDecisionKind,
    WarmupCloseCause,
    WarmupHealth,
    WarmupPreviousState,
    WarmupProgram,
    WarmupProgramState,
    WorkMode,
    WorkType,
)

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def make_decision(**overrides) -> ReadinessDecision:
    data = {
        "decision_id": 1,
        "kind": ReadinessDecisionKind.ELIGIBLE,
        "program_revision": 1,
        "evidence_revision": 1,
        "evaluated_at": NOW,
        "valid_until": NOW + timedelta(minutes=5),
        "blockers": (),
    }
    data.update(overrides)
    return ReadinessDecision(**data)


def make_program(**overrides) -> WarmupProgram:
    data = {
        "account_id": 42,
        "state": WarmupProgramState.WARMING,
        "state_before_attach": WarmupPreviousState.WARMING,
        "state_before_incident": WarmupPreviousState.WARMING,
        "work_mode": WorkMode.NO_WORK,
        "work_type": WorkType.NO_WORK_TYPE,
        "last_work_type": WorkType.NO_WORK_TYPE,
        "work_paused": False,
        "future_shared_allowed": False,
        "behavior_id": "behavior-42",
        "original_behavior_id": "behavior-42",
        "decision": make_decision(),
        "program_revision": 1,
        "evidence_revision": 1,
        "work_revision": 0,
        "work_fence": 0,
        "health": WarmupHealth.HEALTHY,
        "manual_hold": False,
        "incompatible_open": False,
        "unknown_open": False,
        "evidence_fresh": True,
        "close_cause": WarmupCloseCause.NO_CLOSE,
        "detach_count": 0,
        "attach_rejected": 0,
    }
    data.update(overrides)
    return WarmupProgram(**data)

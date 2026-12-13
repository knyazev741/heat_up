"""Typed readiness and pure Program/WorkAssignment transitions."""

from __future__ import annotations

from datetime import datetime, timedelta

from ks_api.domain.warmup.errors import WarmupReadinessError, WarmupTransitionError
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


class WarmupReadinessDomainService:
    DECISION_TTL = timedelta(minutes=5)

    def evaluate(
        self,
        *,
        decision_id: int,
        program_revision: int,
        evidence_revision: int,
        health: WarmupHealth,
        manual_hold: bool,
        evidence_fresh: bool,
        unknown_open: bool,
        close_cause: WarmupCloseCause,
        now: datetime,
    ) -> ReadinessDecision:
        blockers: list[str] = []
        if health != WarmupHealth.HEALTHY:
            blockers.append("health_not_healthy")
        if manual_hold:
            blockers.append("manual_hold")
        if not evidence_fresh:
            blockers.append("evidence_stale")
        if unknown_open:
            blockers.append("unknown_open")
        if close_cause != WarmupCloseCause.NO_CLOSE:
            blockers.append("account_closed")
        return ReadinessDecision(
            decision_id=decision_id,
            kind=ReadinessDecisionKind.ELIGIBLE if not blockers else ReadinessDecisionKind.EXPIRED,
            program_revision=program_revision,
            evidence_revision=evidence_revision,
            evaluated_at=now,
            valid_until=now + self.DECISION_TTL,
            blockers=tuple(blockers),
        )

    def _blockers(self, program: WarmupProgram, now: datetime) -> list[str]:
        decision = program.decision
        if decision is None:
            return ["decision_missing"]
        blockers: list[str] = []
        if decision.kind != ReadinessDecisionKind.ELIGIBLE:
            blockers.append("decision_not_eligible")
        if decision.valid_until <= now:
            blockers.append("decision_expired")
        if decision.program_revision != program.program_revision:
            blockers.append("decision_program_revision_mismatch")
        if decision.evidence_revision != program.evidence_revision:
            blockers.append("decision_evidence_revision_mismatch")
        if program.health != WarmupHealth.HEALTHY:
            blockers.append("health_not_healthy")
        if program.manual_hold:
            blockers.append("manual_hold")
        if not program.evidence_fresh:
            blockers.append("evidence_stale")
        if program.unknown_open:
            blockers.append("unknown_open")
        if program.close_cause != WarmupCloseCause.NO_CLOSE:
            blockers.append("account_closed")
        return blockers

    def assert_eligible(self, program: WarmupProgram, now: datetime) -> None:
        self._assert_eligible(program, now)

    def _assert_eligible(self, program: WarmupProgram, now: datetime) -> None:
        blockers = self._blockers(program, now)
        if blockers:
            raise WarmupReadinessError(blockers[0], account_id=program.account_id, blockers=blockers)

    @staticmethod
    def _require_state(program: WarmupProgram, *states: WarmupProgramState) -> None:
        if program.state not in states:
            raise WarmupTransitionError(
                "invalid_state",
                account_id=program.account_id,
                state=program.state.value,
                expected=[state.value for state in states],
            )

    def become_ready(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.WARMING)
        self._assert_eligible(program, now)
        return program.model_copy(update={"state": WarmupProgramState.READY})

    def reject_attach(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.WARMING, WarmupProgramState.READY)
        if not self._blockers(program, now):
            raise WarmupTransitionError("attach_rejection_requires_blocker", account_id=program.account_id)
        return program.model_copy(update={"attach_rejected": program.attach_rejected + 1})

    def begin_attach(
        self,
        program: WarmupProgram,
        *,
        work_type: WorkType,
        work_mode: WorkMode,
        work_id: int,
        now: datetime,
    ) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.WARMING, WarmupProgramState.READY)
        if work_type == WorkType.NO_WORK_TYPE or work_mode == WorkMode.NO_WORK:
            raise WarmupTransitionError("work_assignment_required", account_id=program.account_id)
        if (
            work_type == WorkType.FUTURE_WORK
            and work_mode == WorkMode.PASSIVE_SHARED
            and not program.future_shared_allowed
        ):
            raise WarmupTransitionError("future_shared_not_allowed", account_id=program.account_id)
        if work_id <= 0:
            raise WarmupTransitionError("invalid_work_id", account_id=program.account_id)
        self._assert_eligible(program, now)
        before = WarmupPreviousState.READY if program.state == WarmupProgramState.READY else WarmupPreviousState.WARMING
        return program.model_copy(
            update={
                "state": WarmupProgramState.ATTACHING,
                "state_before_attach": before,
                "work_mode": work_mode,
                "work_type": work_type,
                "work_id": work_id,
                "work_paused": False,
                "work_revision": program.work_revision + 1,
                "work_fence": program.work_fence + 1,
            }
        )

    def complete_attach(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.ATTACHING)
        self._assert_eligible(program, now)
        if program.incompatible_open:
            raise WarmupTransitionError("incompatible_open", account_id=program.account_id)
        return program.model_copy(
            update={
                "state": WarmupProgramState.ATTACHED,
                "last_work_type": program.work_type,
                "work_paused": False,
                "decision": None,
            }
        )

    def abort_attach(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.ATTACHING)
        if program.incompatible_open or program.unknown_open:
            raise WarmupTransitionError("attach_drain_open", account_id=program.account_id)
        restore_ready = program.state_before_attach == WarmupPreviousState.READY and not self._blockers(program, now)
        return program.model_copy(
            update={
                "state": WarmupProgramState.READY if restore_ready else WarmupProgramState.WARMING,
                "work_mode": WorkMode.NO_WORK,
                "work_type": WorkType.NO_WORK_TYPE,
                "work_id": None,
                "work_paused": False,
                "work_revision": program.work_revision + 1,
                "work_fence": program.work_fence + 1,
                "decision": program.decision if restore_ready else None,
            }
        )

    def detach_work(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.ATTACHED)
        if program.unknown_open:
            raise WarmupTransitionError("unknown_open", account_id=program.account_id)
        if program.health != WarmupHealth.HEALTHY or program.close_cause != WarmupCloseCause.NO_CLOSE:
            raise WarmupTransitionError("detach_health_blocked", account_id=program.account_id)
        return program.model_copy(
            update={
                "state": WarmupProgramState.WARMING,
                "work_mode": WorkMode.NO_WORK,
                "work_type": WorkType.NO_WORK_TYPE,
                "work_id": None,
                "work_paused": False,
                "work_revision": program.work_revision + 1,
                "work_fence": program.work_fence + 1,
                "decision": None,
                "detach_count": program.detach_count + 1,
            }
        )

    def pause_order(self, program: WarmupProgram, *, paused: bool, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.ATTACHED)
        if program.work_type != WorkType.ORDER:
            raise WarmupTransitionError("pause_requires_order", account_id=program.account_id)
        return program.model_copy(update={"work_paused": paused})

    def enter_incident_hold(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        if program.state == WarmupProgramState.INCIDENT_HOLD:
            # Repeat incidents for the same account are a no-op, not a transition error.
            return program
        self._require_state(
            program,
            WarmupProgramState.WARMING,
            WarmupProgramState.READY,
            WarmupProgramState.ATTACHED,
        )
        previous = {
            WarmupProgramState.WARMING: WarmupPreviousState.WARMING,
            WarmupProgramState.READY: WarmupPreviousState.READY,
            WarmupProgramState.ATTACHED: WarmupPreviousState.ATTACHED,
        }[program.state]
        return program.model_copy(
            update={
                "state": WarmupProgramState.INCIDENT_HOLD,
                "state_before_incident": previous,
                "health": WarmupHealth.DEGRADED,
            }
        )

    def recover_to_baseline(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.INCIDENT_HOLD)
        if (
            program.health != WarmupHealth.HEALTHY
            or not program.evidence_fresh
            or program.unknown_open
            or program.close_cause != WarmupCloseCause.NO_CLOSE
        ):
            raise WarmupTransitionError("recovery_evidence_blocked", account_id=program.account_id)
        return program.model_copy(update={"state": WarmupProgramState.BASELINE, "decision": None})

    def finish_incident_detach(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.BASELINE)
        if program.state_before_incident != WarmupPreviousState.ATTACHED:
            raise WarmupTransitionError("incident_work_not_attached", account_id=program.account_id)
        if program.work_mode == WorkMode.NO_WORK:
            raise WarmupTransitionError("incident_work_missing", account_id=program.account_id)
        if program.health != WarmupHealth.HEALTHY or program.unknown_open:
            raise WarmupTransitionError("recovery_evidence_blocked", account_id=program.account_id)
        return program.model_copy(
            update={
                "state": WarmupProgramState.WARMING,
                "state_before_incident": WarmupPreviousState.WARMING,
                "work_mode": WorkMode.NO_WORK,
                "work_type": WorkType.NO_WORK_TYPE,
                "work_id": None,
                "work_paused": False,
                "work_revision": program.work_revision + 1,
                "work_fence": program.work_fence + 1,
                "decision": None,
                "detach_count": program.detach_count + 1,
            }
        )

    def finish_incident_without_work(self, program: WarmupProgram, now: datetime) -> WarmupProgram:
        self._require_state(program, WarmupProgramState.BASELINE)
        if program.state_before_incident == WarmupPreviousState.ATTACHED:
            raise WarmupTransitionError("incident_detach_required", account_id=program.account_id)
        if program.health != WarmupHealth.HEALTHY or program.unknown_open:
            raise WarmupTransitionError("recovery_evidence_blocked", account_id=program.account_id)
        return program.model_copy(
            update={
                "state": WarmupProgramState.WARMING,
                "state_before_incident": WarmupPreviousState.WARMING,
                "work_mode": WorkMode.NO_WORK,
                "work_type": WorkType.NO_WORK_TYPE,
                "work_id": None,
                "work_paused": False,
            }
        )

    def close(self, program: WarmupProgram, cause: WarmupCloseCause, now: datetime) -> WarmupProgram:
        if program.state == WarmupProgramState.CLOSED:
            # Terminal state is idempotent: a repeated close is a no-op.
            return program
        if cause == WarmupCloseCause.NO_CLOSE:
            raise WarmupTransitionError("close_cause_required", account_id=program.account_id)
        return program.model_copy(
            update={
                "state": WarmupProgramState.CLOSED,
                "close_cause": cause,
                "work_mode": WorkMode.NO_WORK,
                "work_type": WorkType.NO_WORK_TYPE,
                "work_id": None,
                "work_paused": False,
                "decision": None,
            }
        )

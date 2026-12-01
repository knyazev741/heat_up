"""Small repositories for warmup decisions, behavior, work and outbox."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.database.model.warmup import (
    WarmupBehaviorProfileModel,
    WarmupHandoffModel,
    WarmupOutboxModel,
    WarmupReadinessDecisionModel,
    WarmupWorkAssignmentModel,
)
from ks_api.database.mysql import mysql
from ks_api.domain.warmup.errors import WarmupDuplicateError, WarmupProgramNotFoundError
from ks_core.schema.warmup import (
    BehaviorInstance,
    ReadinessDecision,
    WarmupHandoff,
    WarmupHandoffState,
    WorkAssignment,
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class WarmupReadinessDecisionRepository:
    async def create(self, *, account_id: int, decision: ReadinessDecision) -> ReadinessDecision:
        await mysql.create(
            WarmupReadinessDecisionModel,
            decision_id=decision.decision_id,
            account_id=account_id,
            kind=decision.kind.value,
            program_revision=decision.program_revision,
            evidence_revision=decision.evidence_revision,
            evaluated_at=decision.evaluated_at,
            valid_until=decision.valid_until,
            blockers=list(decision.blockers),
        )
        return decision


class WarmupBehaviorProfileRepository:
    async def create(self, instance: BehaviorInstance) -> BehaviorInstance:
        await mysql.create(
            WarmupBehaviorProfileModel,
            behavior_id=instance.behavior_id,
            family=instance.family,
            vector=instance.model_dump(mode="json"),
            next_plan_epoch=instance.next_plan_epoch,
        )
        return instance


class WarmupOutboxRepository:
    async def create(
        self,
        *,
        aggregate_id: str,
        revision: int,
        event_type: str,
        payload: dict,
        dedup_key: str,
    ) -> None:
        await mysql.create(
            WarmupOutboxModel,
            aggregate_id=aggregate_id,
            revision=revision,
            event_type=event_type,
            payload=payload,
            dedup_key=dedup_key,
        )


class WarmupHandoffRepository:
    async def get_or_raise(self, handoff_uuid: str) -> WarmupHandoff:
        model = await mysql.first(WarmupHandoffModel.select().where(WarmupHandoffModel.handoff_uuid == handoff_uuid))
        if model is None:
            raise WarmupProgramNotFoundError("handoff_not_found", handoff_uuid=handoff_uuid)
        return WarmupHandoff(
            handoff_uuid=model.handoff_uuid,
            account_id=model.account_id,
            work_id=model.work_id,
            state=model.state,
            decision_id=model.decision_id,
            work_mode=model.work_mode,
            work_type=model.work_type,
            work_revision=model.work_revision,
            work_fence=model.work_fence,
            state_before_attach=model.state_before_attach,
            error=model.error,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )

    async def create(self, handoff: WarmupHandoff) -> WarmupHandoff:
        await mysql.create(
            WarmupHandoffModel,
            handoff_uuid=handoff.handoff_uuid,
            account_id=handoff.account_id,
            work_id=handoff.work_id,
            state=handoff.state.value,
            decision_id=handoff.decision_id,
            work_mode=handoff.work_mode.value,
            work_type=handoff.work_type.value,
            work_revision=handoff.work_revision,
            work_fence=handoff.work_fence,
            state_before_attach=handoff.state_before_attach.value,
            error=handoff.error,
            created_at=handoff.created_at,
            updated_at=handoff.updated_at,
        )
        return handoff

    async def update_state(self, handoff_uuid: str, state: WarmupHandoffState, *, error: str | None = None) -> None:
        rowcount = await mysql.execute(
            WarmupHandoffModel.update(state=state.value, error=error, updated_at=_utcnow()).where(
                WarmupHandoffModel.handoff_uuid == handoff_uuid
            )
        )
        if rowcount == 0:
            raise WarmupProgramNotFoundError("handoff_not_found", handoff_uuid=handoff_uuid)


class WarmupWorkAssignmentRepository:
    async def create(self, assignment: WorkAssignment) -> WorkAssignment:
        await mysql.create(
            WarmupWorkAssignmentModel,
            work_id=assignment.work_id,
            account_id=assignment.account_id,
            work_type=assignment.work_type.value,
            mode=assignment.mode.value,
            priority=assignment.priority,
            revision=assignment.revision,
            work_fence=assignment.work_fence,
            active=assignment.active,
            detached_at=assignment.detached_at,
        )
        return assignment

    async def detach(self, work_id: int) -> None:
        rowcount = await mysql.execute(
            WarmupWorkAssignmentModel.update(active=False, detached_at=_utcnow()).where(
                (WarmupWorkAssignmentModel.work_id == work_id) & (WarmupWorkAssignmentModel.active == True)  # noqa: E712
            )
        )
        if rowcount == 0:
            raise WarmupDuplicateError("work_assignment_not_active", work_id=work_id)

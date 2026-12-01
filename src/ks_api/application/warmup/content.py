"""Target discovery, reviewed knowledge and model assignment use cases."""

from __future__ import annotations

from datetime import datetime

from ks_api.application.warmup.errors import WarmupUseCaseError
from warmup_sqlite import (
    WarmupKnowledgeRepository,
    WarmupModelAssignmentRepository,
    WarmupTargetRepository,
)
from ks_core.schema.warmup import KnowledgeItem, ModelAssignment, WarmupTarget


class DiscoverWarmupTargetUseCase:
    def __init__(self, *, targets: WarmupTargetRepository) -> None:
        self._targets = targets

    async def execute(self, target: WarmupTarget) -> WarmupTarget:
        if target.status not in {"DISCOVERED", "RESOLVED", "OBSERVED", "ELIGIBLE", "REJECTED", "UNCERTAIN"}:
            raise WarmupUseCaseError("invalid_target_status", status=target.status)
        if target.status == "ELIGIBLE" and not target.topics:
            raise WarmupUseCaseError("target_topics_required", account_id=target.account_id)
        return await self._targets.upsert(target)


class ListWarmupTargetsQuery:
    def __init__(self, *, targets: WarmupTargetRepository) -> None:
        self._targets = targets

    async def execute(self, *, account_id: int, interest: str | None = None) -> list[WarmupTarget]:
        return await self._targets.list_eligible(account_id=account_id, interest=interest)


class GetApprovedWarmupKnowledgeQuery:
    def __init__(self, *, knowledge: WarmupKnowledgeRepository) -> None:
        self._knowledge = knowledge

    async def execute(self, *, topic: str, locale: str, now: datetime) -> KnowledgeItem:
        return await self._knowledge.get_approved(topic=topic, locale=locale, now=now)


class AssignWarmupModelsUseCase:
    def __init__(self, *, assignments: WarmupModelAssignmentRepository) -> None:
        self._assignments = assignments

    async def execute(self, *, account_id: int, assignment: ModelAssignment) -> ModelAssignment:
        return await self._assignments.upsert(account_id=account_id, assignment=assignment)


class GetWarmupModelAssignmentQuery:
    def __init__(self, *, assignments: WarmupModelAssignmentRepository) -> None:
        self._assignments = assignments

    async def execute(self, *, account_id: int) -> ModelAssignment:
        return await self._assignments.get_by_account_id(account_id)

"""Targets, reviewed knowledge and per-account model assignment persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.database.model.warmup import (
    WarmupKnowledgeItemModel,
    WarmupModelAssignmentModel,
    WarmupTargetModel,
)
from ks_api.database.mysql import mysql
from ks_api.domain.warmup.errors import WarmupProgramNotFoundError
from ks_core.schema.warmup import KnowledgeItem, ModelAssignment, WarmupTarget


def _now() -> datetime:
    return datetime.now(UTC)


def _target_dto(model: WarmupTargetModel) -> WarmupTarget:
    return WarmupTarget(
        id=model.id,
        account_id=model.account_id,
        peer_id=model.peer_id,
        peer_type=model.peer_type,
        username=model.username,
        status=model.status,
        language=model.language,
        topics=list(model.topics),
        discussion_allowed=model.discussion_allowed,
        membership=model.membership,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class WarmupTargetRepository:
    async def upsert(self, target: WarmupTarget) -> WarmupTarget:
        existing = await mysql.first(
            WarmupTargetModel.select().where(
                (WarmupTargetModel.account_id == target.account_id)
                & (WarmupTargetModel.peer_type == target.peer_type)
                & (WarmupTargetModel.peer_id == target.peer_id)
            )
        )
        values = {
            "status": target.status,
            "language": target.language,
            "topics": target.topics,
            "discussion_allowed": target.discussion_allowed,
            "membership": target.membership,
            "username": target.username,
            "updated_at": _now(),
        }
        if existing is None:
            create_values = dict(values)
            create_values.pop("username")
            await mysql.create(
                WarmupTargetModel,
                account_id=target.account_id,
                peer_id=target.peer_id,
                peer_type=target.peer_type,
                username=target.username,
                **create_values,
            )
        else:
            await mysql.execute(WarmupTargetModel.update(values).where(WarmupTargetModel.id == existing.id))
        return await self.get_by_peer(
            account_id=target.account_id,
            peer_type=target.peer_type,
            peer_id=target.peer_id,
        )

    async def get_by_peer(self, *, account_id: int, peer_type: str, peer_id: int) -> WarmupTarget:
        model = await mysql.first(
            WarmupTargetModel.select().where(
                (WarmupTargetModel.account_id == account_id)
                & (WarmupTargetModel.peer_type == peer_type)
                & (WarmupTargetModel.peer_id == peer_id)
            )
        )
        if model is None:
            raise WarmupProgramNotFoundError("target_not_found", account_id=account_id, peer_id=peer_id)
        return _target_dto(model)

    async def list_eligible(self, *, account_id: int, interest: str | None = None) -> list[WarmupTarget]:
        query = WarmupTargetModel.select().where(
            (WarmupTargetModel.account_id == account_id) & (WarmupTargetModel.status == "ELIGIBLE")
        )
        targets = [_target_dto(model) for model in await mysql.execute(query)]
        if interest is None:
            return targets
        return [target for target in targets if interest in target.topics]


class WarmupKnowledgeRepository:
    async def get_approved(self, *, topic: str, locale: str, now: datetime) -> KnowledgeItem:
        model = await mysql.first(
            WarmupKnowledgeItemModel.select()
            .where(
                (WarmupKnowledgeItemModel.topic == topic)
                & (WarmupKnowledgeItemModel.locale == locale)
                & (WarmupKnowledgeItemModel.review_state == "APPROVED")
                & (WarmupKnowledgeItemModel.valid_from <= now)
                & (WarmupKnowledgeItemModel.valid_until > now)
            )
            .order_by(WarmupKnowledgeItemModel.version.desc())
            .limit(1)
        )
        if model is None:
            raise WarmupProgramNotFoundError("approved_knowledge_not_found", topic=topic, locale=locale)
        return KnowledgeItem(
            id=model.id,
            version=model.version,
            topic=model.topic,
            locale=model.locale,
            content=model.content,
            applicability=model.applicability,
            source_ref=model.source_ref,
            review_state=model.review_state,
            risk_level=model.risk_level,
            valid_from=model.valid_from,
            valid_until=model.valid_until,
            created_at=model.created_at,
        )


class WarmupModelAssignmentRepository:
    async def get_by_account_id(self, account_id: int) -> ModelAssignment:
        model = await mysql.first(
            WarmupModelAssignmentModel.select().where(WarmupModelAssignmentModel.account_id == account_id)
        )
        if model is None:
            raise WarmupProgramNotFoundError("model_assignment_not_found", account_id=account_id)
        return ModelAssignment(planner=model.planner_profile, writer=model.writer_profile)

    async def upsert(self, *, account_id: int, assignment: ModelAssignment) -> ModelAssignment:
        values = {
            "planner_profile": assignment.planner.model_dump(mode="json"),
            "writer_profile": assignment.writer.model_dump(mode="json"),
            "updated_at": _now(),
        }
        existing = await mysql.first(
            WarmupModelAssignmentModel.select().where(WarmupModelAssignmentModel.account_id == account_id)
        )
        if existing is None:
            await mysql.create(WarmupModelAssignmentModel, account_id=account_id, **values)
        else:
            await mysql.execute(
                WarmupModelAssignmentModel.update(values).where(WarmupModelAssignmentModel.account_id == account_id)
            )
        return assignment

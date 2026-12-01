"""ConversationThread persistence and per-post one-shot transitions."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.database.model.warmup import WarmupConversationModel
from ks_api.database.mysql import mysql
from ks_api.domain.warmup.errors import WarmupProgramNotFoundError
from ks_core.schema.warmup import WarmupConversation


def _now() -> datetime:
    return datetime.now(UTC)


def _dto(model: WarmupConversationModel) -> WarmupConversation:
    return WarmupConversation(
        id=model.id,
        account_id=model.account_id,
        peer_id=model.peer_id,
        topic_id=model.topic_id,
        root_message_id=model.root_message_id,
        thread_epoch=model.thread_epoch,
        state=model.state,
        context=model.context,
        last_incoming_id=model.last_incoming_id,
        last_outgoing_id=model.last_outgoing_id,
        turn_count=model.turn_count,
        expires_at=model.expires_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class WarmupConversationRepository:
    async def _get(
        self,
        *,
        account_id: int,
        peer_id: int,
        topic_id: int | None,
        root_message_id: int,
        thread_epoch: int,
    ) -> WarmupConversationModel | None:
        return await mysql.first(
            WarmupConversationModel.select().where(
                (WarmupConversationModel.account_id == account_id)
                & (WarmupConversationModel.peer_id == peer_id)
                & (WarmupConversationModel.topic_id == topic_id)
                & (WarmupConversationModel.root_message_id == root_message_id)
                & (WarmupConversationModel.thread_epoch == thread_epoch)
            )
        )

    async def record_incoming(
        self,
        *,
        account_id: int,
        peer_id: int,
        topic_id: int | None,
        root_message_id: int,
        thread_epoch: int,
        state: str,
        context: dict,
        incoming_message_id: int,
        expires_at: datetime | None = None,
    ) -> WarmupConversation:
        existing = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        values = {
            "state": state,
            "context": context,
            "last_incoming_id": incoming_message_id,
            "turn_count": (existing.turn_count + 1) if existing else 1,
            "expires_at": expires_at,
            "updated_at": _now(),
        }
        if existing is None:
            await mysql.create(
                WarmupConversationModel,
                account_id=account_id,
                peer_id=peer_id,
                topic_id=topic_id,
                root_message_id=root_message_id,
                thread_epoch=thread_epoch,
                last_outgoing_id=None,
                **values,
            )
        else:
            await mysql.execute(WarmupConversationModel.update(values).where(WarmupConversationModel.id == existing.id))
        return _dto(
            await self._get(
                account_id=account_id,
                peer_id=peer_id,
                topic_id=topic_id,
                root_message_id=root_message_id,
                thread_epoch=thread_epoch,
            )
        )

    async def mark_one_shot(
        self,
        *,
        account_id: int,
        peer_id: int,
        topic_id: int | None,
        root_message_id: int,
        thread_epoch: int,
        outgoing_message_id: int,
        context: dict,
    ) -> WarmupConversation:
        existing = await self._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
        )
        if existing is not None and existing.last_outgoing_id is not None:
            raise WarmupProgramNotFoundError(
                "one_shot_already_completed", account_id=account_id, root_message_id=root_message_id
            )
        values = {
            "state": "ONE_SHOT_COMPLETE",
            "context": context,
            "last_outgoing_id": outgoing_message_id,
            "turn_count": 1,
            "updated_at": _now(),
        }
        if existing is None:
            await mysql.create(
                WarmupConversationModel,
                account_id=account_id,
                peer_id=peer_id,
                topic_id=topic_id,
                root_message_id=root_message_id,
                thread_epoch=thread_epoch,
                last_incoming_id=None,
                **values,
            )
        else:
            await mysql.execute(WarmupConversationModel.update(values).where(WarmupConversationModel.id == existing.id))
        return _dto(
            await self._get(
                account_id=account_id,
                peer_id=peer_id,
                topic_id=topic_id,
                root_message_id=root_message_id,
                thread_epoch=thread_epoch,
            )
        )

    async def get_or_raise(self, conversation_id: int) -> WarmupConversation:
        model = await mysql.first(WarmupConversationModel.select().where(WarmupConversationModel.id == conversation_id))
        if model is None:
            raise WarmupProgramNotFoundError("conversation_not_found", conversation_id=conversation_id)
        return _dto(model)

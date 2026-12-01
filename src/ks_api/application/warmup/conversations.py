"""ConversationThread transitions for one-shot shared comments."""

from __future__ import annotations

from warmup_sqlite import WarmupConversationRepository
from ks_core.schema.warmup import WarmupConversation


class MarkWarmupOneShotCompleteUseCase:
    def __init__(self, *, conversations: WarmupConversationRepository) -> None:
        self._conversations = conversations

    async def execute(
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
        return await self._conversations.mark_one_shot(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=topic_id,
            root_message_id=root_message_id,
            thread_epoch=thread_epoch,
            outgoing_message_id=outgoing_message_id,
            context=context,
        )

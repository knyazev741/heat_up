import pytest

from ks_api.application.warmup.conversations import MarkWarmupOneShotCompleteUseCase
from ks_api.database.model.warmup import WarmupConversationModel
from ks_api.database.mysql import init_db, mysql, peewee_database
from ks_api.database.repository.warmup_conversation_repository import WarmupConversationRepository
from ks_api.domain.warmup.errors import WarmupProgramNotFoundError


@pytest.mark.asyncio
async def test_one_shot_conversation_is_durable_and_cannot_be_replayed() -> None:
    await init_db()
    repo = WarmupConversationRepository()
    account_id = 424243
    with peewee_database:
        await mysql.execute(WarmupConversationModel.delete().where(WarmupConversationModel.account_id == account_id))
        use_case = MarkWarmupOneShotCompleteUseCase(conversations=repo)
        thread = await use_case.execute(
            account_id=account_id,
            peer_id=-100424243,
            topic_id=88,
            root_message_id=777,
            thread_epoch=1,
            outgoing_message_id=9001,
            context={"post": "example"},
        )

        assert thread.id is not None
        assert thread.state == "ONE_SHOT_COMPLETE"
        assert thread.last_outgoing_id == 9001

        with pytest.raises(WarmupProgramNotFoundError):
            await use_case.execute(
                account_id=account_id,
                peer_id=-100424243,
                topic_id=88,
                root_message_id=777,
                thread_epoch=1,
                outgoing_message_id=9002,
                context={},
            )

        incoming = await repo.record_incoming(
            account_id=account_id,
            peer_id=-100424243,
            topic_id=88,
            root_message_id=778,
            thread_epoch=1,
            state="SHARED_OBSERVED",
            context={"text": "answer"},
            incoming_message_id=778,
        )
        assert incoming.last_incoming_id == 778
        assert incoming.turn_count == 1

        await mysql.execute(WarmupConversationModel.delete().where(WarmupConversationModel.account_id == account_id))

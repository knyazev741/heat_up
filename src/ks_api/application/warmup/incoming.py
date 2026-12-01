"""Apply subscription messages to reactive warmup conversations."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from ks_api.application.warmup.episodes import PlanWarmupEpisodeUseCase
from warmup_sqlite import WarmupConversationRepository
from warmup_sqlite import WarmupProgramRepository
from warmup_sqlite import WarmupSignalRepository
from ks_core.schema.warmup import WarmupEpisode, WorkMode


class ApplyWarmupIncomingMessageUseCase:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        signals: WarmupSignalRepository,
        plan: PlanWarmupEpisodeUseCase,
        conversations: WarmupConversationRepository,
    ) -> None:
        self._programs = programs
        self._signals = signals
        self._plan = plan
        self._conversations = conversations

    async def execute(
        self,
        *,
        account_id: int,
        peer_id: int,
        message_id: int,
        subscription_id: str | None,
        received_at: datetime,
        payload: dict,
    ) -> WarmupEpisode | None:
        dedup_key = f"{account_id}:{peer_id}:{message_id}"
        fresh = await self._signals.create_if_new(
            account_id=account_id,
            source="subscription",
            scope="message",
            payload=payload,
            dedup_key=dedup_key,
            observed_at=received_at,
        )
        if not fresh:
            return None
        program = await self._programs.get_by_account_id(account_id)
        if program is None or program.state.value in {"incident_hold", "closed"}:
            return None
        root_message_id = payload.get("reply_to_msg_id") or payload.get("thread_root_id") or message_id
        existing = await self._conversations._get(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=payload.get("topic_id"),
            root_message_id=root_message_id,
            thread_epoch=max(1, program.work_fence),
        )
        if existing and datetime.fromisoformat(existing["updated_at"]) > received_at:
            return None
        conversation = await self._conversations.record_incoming(
            account_id=account_id,
            peer_id=peer_id,
            topic_id=payload.get("topic_id"),
            root_message_id=root_message_id,
            thread_epoch=max(1, program.work_fence),
            state="SHARED_OBSERVED" if program.work_mode != WorkMode.NO_WORK else "AWAITING_REPLY",
            context=payload,
            incoming_message_id=message_id,
            expires_at=received_at + timedelta(hours=72),
        )
        if conversation.turn_count >= 3 or conversation.state == "CLOSED":
            return None
        if conversation.expires_at and conversation.expires_at <= received_at:
            return None
        if program.work_mode != WorkMode.NO_WORK:
            return None
        # Ordinary channel posts are evidence only. Reactive Episodes are created
        # exclusively for an explicit reply or mention of this account.
        if not payload.get("reply_to_msg_id") and not payload.get("mentioned"):
            return None
        if payload.get("correct_own_answer"):
            goal = "correct_own_answer"
        elif payload.get("mentioned"):
            goal = "answer_mention"
        elif conversation.turn_count > 1:
            goal = "merge_thread_replies"
        else:
            goal = "continue_after_answer"
        return await self._plan.execute(
            account_id=account_id,
            goal=goal,
            planned_start=received_at,
            planned_end=received_at + timedelta(minutes=5),
            expected_work_fence=program.work_fence,
            target={
                "peer_id": peer_id,
                "peer_type": payload.get("peer_type", "channel"),
                "username": payload.get("username"),
                "target_id": payload.get("target_id"),
                "message_id": root_message_id,
                "incoming_message_id": message_id,
                "subscription_id": subscription_id,
                "membership": payload.get("membership", "joined"),
                "discussion_allowed": payload.get("discussion_allowed", False),
                "language": payload.get("language"),
                "context": payload,
            },
            operation_id=str(uuid.uuid5(uuid.NAMESPACE_URL, dedup_key)),
        )

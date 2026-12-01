"""Episode and immutable Action persistence for warmup execution."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.database.model.warmup import WarmupActionModel, WarmupEpisodeModel
from ks_api.database.mysql import mysql
from ks_api.domain.warmup.errors import WarmupConcurrencyError, WarmupDuplicateError, WarmupProgramNotFoundError
from ks_core.schema.warmup import (
    WarmupAction,
    WarmupActionOutcome,
    WarmupActionState,
    WarmupEpisode,
    WarmupEpisodeState,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _episode_dto(model: WarmupEpisodeModel) -> WarmupEpisode:
    return WarmupEpisode(
        id=model.id,
        episode_uuid=model.episode_uuid,
        account_id=model.account_id,
        program_revision=model.program_revision,
        work_fence=model.work_fence,
        work_id=model.work_id,
        origin=model.origin,
        coexistence_policy=model.coexistence_policy,
        policy_version=model.policy_version,
        behavior_profile_version=model.behavior_profile_version,
        target=model.target,
        planned_start=model.planned_start,
        planned_end=model.planned_end,
        goal=model.goal,
        state=model.state,
        reason=model.reason,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _action_dto(model: WarmupActionModel) -> WarmupAction:
    return WarmupAction(
        action_uuid=model.action_uuid,
        episode_id=model.episode_id,
        account_id=model.account_id,
        request_id=model.request_id,
        origin=model.origin,
        action_class=model.action_class,
        state=model.state,
        outcome=model.outcome,
        semantic_dedup_key=model.semantic_dedup_key,
        target=model.target,
        payload=model.payload,
        context_hash=model.context_hash,
        not_before=model.not_before,
        deadline=model.deadline,
        ks_go_task_uuid=model.ks_go_task_uuid,
        submitted_at=model.submitted_at,
        completed_at=model.completed_at,
        result=model.result,
        task_error=model.task_error,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class WarmupEpisodeRepository:
    async def create(self, episode: WarmupEpisode) -> WarmupEpisode:
        await mysql.create(
            WarmupEpisodeModel,
            episode_uuid=episode.episode_uuid,
            account_id=episode.account_id,
            program_revision=episode.program_revision,
            work_fence=episode.work_fence,
            work_id=episode.work_id,
            origin=episode.origin.value,
            coexistence_policy=episode.coexistence_policy.value,
            policy_version=episode.policy_version,
            behavior_profile_version=episode.behavior_profile_version,
            target=episode.target,
            planned_start=episode.planned_start,
            planned_end=episode.planned_end,
            goal=episode.goal,
            state=episode.state.value,
            reason=episode.reason,
            created_at=episode.created_at,
            updated_at=episode.updated_at,
        )
        return episode

    async def get_by_uuid(self, episode_uuid: str) -> WarmupEpisode | None:
        model = await mysql.first(WarmupEpisodeModel.select().where(WarmupEpisodeModel.episode_uuid == episode_uuid))
        return _episode_dto(model) if model else None

    async def get_or_raise(self, episode_uuid: str) -> WarmupEpisode:
        episode = await self.get_by_uuid(episode_uuid)
        if episode is None:
            raise WarmupProgramNotFoundError("episode_not_found", episode_uuid=episode_uuid)
        return episode

    async def recover_running(self, *, now: datetime) -> int:
        return await mysql.execute(
            WarmupEpisodeModel.update(state=WarmupEpisodeState.SCHEDULED.value, updated_at=_now()).where(
                (WarmupEpisodeModel.state == WarmupEpisodeState.RUNNING.value) & (WarmupEpisodeModel.updated_at <= now)
            )
        )

    async def expire_stale(self, *, now: datetime) -> int:
        return await mysql.execute(
            WarmupEpisodeModel.update(
                state=WarmupEpisodeState.EXPIRED.value, reason="planned_window_expired", updated_at=_now()
            ).where(
                (WarmupEpisodeModel.planned_end < now)
                & WarmupEpisodeModel.state.in_(
                    [
                        WarmupEpisodeState.SCHEDULED.value,
                        WarmupEpisodeState.ADMITTED.value,
                        WarmupEpisodeState.RUNNING.value,
                    ]
                )
            )
        )

    async def mark_noop(self, episode_uuid: str, *, reason: str) -> WarmupEpisode:
        rowcount = await mysql.execute(
            WarmupEpisodeModel.update(state=WarmupEpisodeState.NOOP.value, reason=reason, updated_at=_now()).where(
                (WarmupEpisodeModel.episode_uuid == episode_uuid)
                & WarmupEpisodeModel.state.in_(
                    [
                        WarmupEpisodeState.SCHEDULED.value,
                        WarmupEpisodeState.ADMITTED.value,
                        WarmupEpisodeState.RUNNING.value,
                    ]
                )
            )
        )
        if rowcount == 0:
            raise WarmupConcurrencyError("episode_noop_conflict", episode_uuid=episode_uuid)
        return await self.get_or_raise(episode_uuid)

    async def list_due(self, *, now: datetime, limit: int) -> list[WarmupEpisode]:
        query = (
            WarmupEpisodeModel.select()
            .where(
                WarmupEpisodeModel.state.in_([WarmupEpisodeState.SCHEDULED.value, WarmupEpisodeState.ADMITTED.value])
                & (WarmupEpisodeModel.planned_start <= now)
            )
            .order_by(WarmupEpisodeModel.planned_start)
            .limit(limit)
        )
        return [_episode_dto(model) for model in await mysql.execute(query)]

    async def transition(self, episode: WarmupEpisode, *, expected_state: WarmupEpisodeState) -> WarmupEpisode:
        rowcount = await mysql.execute(
            WarmupEpisodeModel.update(state=episode.state.value, reason=episode.reason, updated_at=_now()).where(
                (WarmupEpisodeModel.episode_uuid == episode.episode_uuid)
                & (WarmupEpisodeModel.state == expected_state.value)
            )
        )
        if rowcount == 0:
            raise WarmupConcurrencyError("episode_state_conflict", episode_uuid=episode.episode_uuid)
        return await self.get_or_raise(episode.episode_uuid)


class WarmupActionRepository:
    async def create(self, action: WarmupAction) -> WarmupAction:
        await mysql.create(
            WarmupActionModel,
            action_uuid=action.action_uuid,
            episode_id=action.episode_id,
            account_id=action.account_id,
            request_id=action.request_id,
            origin=action.origin.value,
            action_class=action.action_class.value,
            state=action.state.value,
            outcome=action.outcome.value,
            semantic_dedup_key=action.semantic_dedup_key,
            target=action.target,
            payload=action.payload,
            context_hash=action.context_hash,
            not_before=action.not_before,
            deadline=action.deadline,
            ks_go_task_uuid=action.ks_go_task_uuid,
            submitted_at=action.submitted_at,
            completed_at=action.completed_at,
            result=action.result,
            task_error=action.task_error,
            created_at=action.created_at,
            updated_at=action.updated_at,
        )
        return action

    async def get_by_request_id(self, request_id: str) -> WarmupAction | None:
        model = await mysql.first(WarmupActionModel.select().where(WarmupActionModel.request_id == request_id))
        return _action_dto(model) if model else None

    async def get_or_raise(self, request_id: str) -> WarmupAction:
        action = await self.get_by_request_id(request_id)
        if action is None:
            raise WarmupProgramNotFoundError("action_not_found", request_id=request_id)
        return action

    async def mark_submitted(self, action: WarmupAction) -> WarmupAction:
        if action.ks_go_task_uuid is None:
            raise WarmupDuplicateError("missing_task_uuid", request_id=action.request_id)
        rowcount = await mysql.execute(
            WarmupActionModel.update(
                state=WarmupActionState.SUBMITTED.value,
                ks_go_task_uuid=action.ks_go_task_uuid,
                submitted_at=action.submitted_at or _now(),
                updated_at=_now(),
            ).where(
                (WarmupActionModel.request_id == action.request_id)
                & (WarmupActionModel.state.in_([WarmupActionState.RESERVED.value, WarmupActionState.SUBMITTED.value]))
            )
        )
        if rowcount == 0:
            raise WarmupConcurrencyError("action_submit_conflict", request_id=action.request_id)
        return await self.get_or_raise(action.request_id)

    async def list_unknown(self, *, now: datetime, limit: int) -> list[WarmupAction]:
        query = (
            WarmupActionModel.select()
            .where(
                (WarmupActionModel.outcome == WarmupActionOutcome.UNKNOWN.value) & (WarmupActionModel.updated_at <= now)
            )
            .order_by(WarmupActionModel.updated_at)
            .limit(limit)
        )
        return [_action_dto(model) for model in await mysql.execute(query)]

    async def apply_outcome(self, action: WarmupAction) -> WarmupAction:
        rowcount = await mysql.execute(
            WarmupActionModel.update(
                state=action.state.value,
                outcome=action.outcome.value,
                result=action.result,
                task_error=action.task_error,
                completed_at=action.completed_at,
                updated_at=_now(),
            ).where(WarmupActionModel.request_id == action.request_id)
        )
        if rowcount == 0:
            raise WarmupConcurrencyError("action_outcome_conflict", request_id=action.request_id)
        return await self.get_or_raise(action.request_id)

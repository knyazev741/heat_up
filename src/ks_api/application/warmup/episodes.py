"""Episode planning and immutable Action admission/outcome use cases."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from ks_api.application.warmup.errors import WarmupUseCaseError
from warmup_sqlite import WarmupActionRepository, WarmupEpisodeRepository
from warmup_sqlite import WarmupProgramRepository
from ks_api.database.uow.unit_of_work import unit_of_work
from ks_api.domain.warmup.capabilities import WarmupCapabilityPolicy
from ks_api.domain.warmup.experiments import WarmupExperimentPolicy
from ks_core.schema.warmup import (
    ScenarioMode,
    WarmupAction,
    WarmupActionClass,
    WarmupActionOrigin,
    WarmupActionOutcome,
    WarmupActionState,
    WarmupEpisode,
    WarmupEpisodeState,
    WarmupExperimentArm,
    WarmupHealth,
    WarmupProgram,
    WarmupProgramState,
    WorkMode,
)
from ks_core.warmup.models import WarmupPlanner
from ks_core.warmup.scenarios import SCENARIOS, ScenarioRegistry


class PlanWarmupEpisodeUseCase:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        episodes: WarmupEpisodeRepository,
        scenarios: ScenarioRegistry | None = None,
        planner: WarmupPlanner | None = None,
        experiment: WarmupExperimentPolicy | None = None,
    ) -> None:
        self._programs = programs
        self._episodes = episodes
        self._scenarios = scenarios or ScenarioRegistry()
        self._planner = planner
        self._experiment = experiment

    async def execute(
        self,
        *,
        account_id: int,
        goal: str,
        planned_start: datetime,
        planned_end: datetime,
        expected_work_fence: int,
        target: dict | None = None,
        operation_id: str | None = None,
    ) -> WarmupEpisode:
        if planned_end <= planned_start:
            raise WarmupUseCaseError("invalid_episode_window", account_id=account_id)
        if goal == "auto":
            if self._planner is None:
                raise WarmupUseCaseError("planner_unavailable", account_id=account_id)
            allowed_goals = [scenario.goal for scenario in SCENARIOS]
            goal = await self._planner.choose_goal(snapshot=target or {}, allowed_goals=allowed_goals)
            if goal is None:
                raise WarmupUseCaseError("planner_abstain", account_id=account_id)
        if operation_id is not None:
            existing = await self._episodes.get_by_uuid(operation_id)
            if existing is not None:
                return existing
        program = await self._programs.get_or_raise(account_id)
        if program.close_cause.value != "no_close" or program.manual_hold:
            raise WarmupUseCaseError("program_not_active", account_id=account_id)
        if expected_work_fence != program.work_fence:
            raise WarmupUseCaseError("stale_work_fence", account_id=account_id)
        if self._experiment is not None:
            arm = await self._experiment.arm_for(account_id=account_id, behavior_id=program.behavior_id)
            if arm == WarmupExperimentArm.CONTROL:
                return self._noop_episode(program, goal, planned_start, planned_end, "experiment_control")
            if program.work_mode == WorkMode.PASSIVE_SHARED and arm != WarmupExperimentArm.SHARED_EXPERIMENT:
                return self._noop_episode(program, goal, planned_start, planned_end, "experiment_shared_not_allowed")
            if goal in _PUBLIC_GOALS and not WarmupExperimentPolicy.permits(arm, shared=False, public=True):
                return self._noop_episode(program, goal, planned_start, planned_end, "experiment_arm_blocked")
        if program.state.value == "attached" and program.work_mode == WorkMode.EXCLUSIVE:
            now = datetime.now(UTC)
            return WarmupEpisode(
                episode_uuid=operation_id or str(uuid.uuid4()),
                account_id=account_id,
                program_revision=program.program_revision,
                work_fence=program.work_fence,
                work_id=program.work_id,
                origin=WarmupActionOrigin.WARMUP,
                coexistence_policy=WorkMode.EXCLUSIVE,
                policy_version=1,
                behavior_profile_version=1,
                target=target or {},
                planned_start=planned_start,
                planned_end=planned_end,
                goal=goal,
                state=WarmupEpisodeState.NOOP,
                reason="work_exclusive",
                created_at=now,
                updated_at=now,
            )
        origin = (
            WarmupActionOrigin.WARMUP_SHARED
            if program.work_mode == WorkMode.PASSIVE_SHARED
            else WarmupActionOrigin.WARMUP
        )
        coexistence = program.work_mode if program.work_mode != WorkMode.NO_WORK else WorkMode.EXCLUSIVE
        mode = ScenarioMode.PASSIVE_SHARED if program.work_mode == WorkMode.PASSIVE_SHARED else ScenarioMode.COMMUNITY
        if self._scenarios.resolve(goal, mode) is None:
            raise WarmupUseCaseError("scenario_not_allowed", account_id=account_id, goal=goal, mode=mode.value)
        now = datetime.now(UTC)
        episode = WarmupEpisode(
            episode_uuid=operation_id or str(uuid.uuid4()),
            account_id=account_id,
            program_revision=program.program_revision,
            work_fence=program.work_fence,
            work_id=program.work_id,
            origin=origin,
            coexistence_policy=coexistence,
            policy_version=1,
            behavior_profile_version=1,
            target=target or {},
            planned_start=planned_start,
            planned_end=planned_end,
            goal=goal,
            state=WarmupEpisodeState.SCHEDULED,
            created_at=now,
            updated_at=now,
        )
        async with unit_of_work():
            return await self._episodes.create(episode)

    def _noop_episode(
        self,
        program: WarmupProgram,
        goal: str,
        planned_start: datetime,
        planned_end: datetime,
        reason: str,
    ) -> WarmupEpisode:
        now = datetime.now(UTC)
        return WarmupEpisode(
            episode_uuid=str(uuid.uuid4()),
            account_id=program.account_id,
            program_revision=program.program_revision,
            work_fence=program.work_fence,
            work_id=program.work_id,
            origin=WarmupActionOrigin.WARMUP,
            coexistence_policy=WorkMode.EXCLUSIVE,
            policy_version=1,
            behavior_profile_version=1,
            planned_start=planned_start,
            planned_end=planned_end,
            goal=goal,
            state=WarmupEpisodeState.NOOP,
            reason=reason,
            created_at=now,
            updated_at=now,
        )


class AdmitWarmupActionUseCase:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        episodes: WarmupEpisodeRepository,
        actions: WarmupActionRepository,
        capabilities: WarmupCapabilityPolicy,
    ) -> None:
        self._programs = programs
        self._episodes = episodes
        self._actions = actions
        self._capabilities = capabilities

    async def execute(
        self,
        *,
        episode_uuid: str,
        request_id: str,
        action_class: WarmupActionClass,
        target: dict,
        payload: dict,
        context_hash: str,
        not_before: datetime,
        deadline: datetime,
        expected_work_fence: int,
        now: datetime | None = None,
    ) -> WarmupAction:
        current = now or datetime.now(UTC)
        if deadline <= not_before:
            raise WarmupUseCaseError("invalid_action_window", request_id=request_id)
        if now is not None and current < not_before:
            raise WarmupUseCaseError("action_not_due", request_id=request_id)
        if now is not None and current >= deadline:
            raise WarmupUseCaseError("action_window_expired", request_id=request_id)
        if not context_hash:
            raise WarmupUseCaseError("context_hash_required", request_id=request_id)
        episode = await self._episodes.get_or_raise(episode_uuid)
        if episode.state not in {
            WarmupEpisodeState.SCHEDULED,
            WarmupEpisodeState.ADMITTED,
            WarmupEpisodeState.RUNNING,
        }:
            raise WarmupUseCaseError("episode_not_executable", request_id=request_id)
        existing = await self._actions.get_by_request_id(request_id)
        if existing is not None:
            if (
                existing.episode_id != episode.id
                or existing.action_class != action_class
                or existing.context_hash != context_hash
            ):
                raise WarmupUseCaseError("request_id_conflict", request_id=request_id)
            return existing
        program = await self._programs.get_or_raise(episode.account_id)
        if episode.work_fence != expected_work_fence or program.work_fence != expected_work_fence:
            raise WarmupUseCaseError("stale_work_fence", request_id=request_id)
        if program.state == WarmupProgramState.ATTACHING:
            raise WarmupUseCaseError("handoff_in_progress", request_id=request_id)
        if program.state in {WarmupProgramState.INCIDENT_HOLD, WarmupProgramState.CLOSED}:
            raise WarmupUseCaseError("program_not_active", request_id=request_id)
        if program.health != WarmupHealth.HEALTHY or not program.evidence_fresh:
            raise WarmupUseCaseError("stale_health_evidence", request_id=request_id)
        if program.manual_hold:
            raise WarmupUseCaseError("manual_hold", request_id=request_id)
        if program.unknown_open:
            raise WarmupUseCaseError("unknown_open", request_id=request_id)
        mode = (
            ScenarioMode.PASSIVE_SHARED
            if episode.coexistence_policy == WorkMode.PASSIVE_SHARED
            else ScenarioMode.COMMUNITY
        )
        self._capabilities.assert_allowed(mode, action_class)
        peer_key = (
            target.get("peer_id")
            or target.get("username")
            or target.get("peer", {}).get("id")
            or "unknown"
        )
        semantic_dedup_key = (
            f"{episode.account_id}:{peer_key}:{target.get('message_id') or target.get('incoming_message_id') or 'target'}:"
            f"{action_class.value}:{episode.goal}"
        )
        existing_semantic = await self._actions.get_by_semantic_key(
            account_id=episode.account_id,
            semantic_dedup_key=semantic_dedup_key,
        )
        if existing_semantic is not None:
            return existing_semantic
        action = WarmupAction(
            action_uuid=str(uuid.uuid4()),
            episode_id=episode.id,
            account_id=episode.account_id,
            request_id=request_id,
            origin=episode.origin,
            action_class=action_class,
            state=WarmupActionState.RESERVED,
            outcome=WarmupActionOutcome.NO_OUTCOME,
            semantic_dedup_key=semantic_dedup_key,
            target=target,
            payload=payload,
            context_hash=context_hash,
            not_before=not_before,
            deadline=deadline,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        if action.episode_id <= 0:
            raise WarmupUseCaseError("episode_persistence_identity_missing", episode_uuid=episode_uuid)
        async with unit_of_work():
            return await self._actions.create(action)


_PUBLIC_GOALS = {
    "react_to_post",
    "comment_on_post",
    "clarify_question",
    "answer_question",
    "contribute_discussion",
    "reply_forum_topic",
    "continue_after_answer",
    "correct_own_answer",
    "answer_mention",
    "merge_thread_replies",
    "vote_poll",
    "shared_react",
    "bot_button",
}


class MarkWarmupActionSubmittedUseCase:
    def __init__(self, *, actions: WarmupActionRepository) -> None:
        self._actions = actions

    async def execute(
        self, *, request_id: str, ks_go_task_uuid: str | None = None, submitted_at: datetime | None = None
    ) -> WarmupAction:
        action = await self._actions.get_or_raise(request_id)
        action.ks_go_task_uuid = ks_go_task_uuid
        action.submitted_at = submitted_at or datetime.now(UTC)
        return await self._actions.mark_submitted(action)


class ApplyWarmupActionOutcomeUseCase:
    def __init__(self, *, actions: WarmupActionRepository, programs: WarmupProgramRepository | None = None) -> None:
        self._actions = actions
        self._programs = programs

    async def execute(
        self,
        *,
        request_id: str,
        outcome: WarmupActionOutcome,
        result: dict | None,
        task_error: dict | None,
        completed_at: datetime | None = None,
    ) -> WarmupAction:
        action = await self._actions.get_or_raise(request_id)
        if action.state not in {WarmupActionState.SUBMITTED, WarmupActionState.UNKNOWN}:
            raise WarmupUseCaseError("invalid_outcome_state", request_id=request_id)
        if action.outcome == WarmupActionOutcome.UNKNOWN and outcome not in {
            WarmupActionOutcome.RECONCILED_SUCCESS,
            WarmupActionOutcome.RECONCILED_FAILED,
        }:
            raise WarmupUseCaseError("reconcile_requires_unknown", request_id=request_id)
        if action.outcome in {
            WarmupActionOutcome.SUCCEEDED,
            WarmupActionOutcome.RECONCILED_SUCCESS,
            WarmupActionOutcome.FAILED,
            WarmupActionOutcome.RECONCILED_FAILED,
        } and outcome != action.outcome:
            raise WarmupUseCaseError("terminal_action_immutable", request_id=request_id)
        action.outcome = outcome
        action.result = result
        action.task_error = task_error
        action.completed_at = completed_at or datetime.now(UTC)
        action.state = {
            WarmupActionOutcome.SUCCEEDED: WarmupActionState.SUCCEEDED,
            WarmupActionOutcome.RECONCILED_SUCCESS: WarmupActionState.SUCCEEDED,
            WarmupActionOutcome.FAILED: WarmupActionState.FAILED,
            WarmupActionOutcome.RECONCILED_FAILED: WarmupActionState.FAILED,
            WarmupActionOutcome.UNKNOWN: WarmupActionState.UNKNOWN,
            WarmupActionOutcome.YIELDED: WarmupActionState.CANCELLED,
        }.get(outcome, WarmupActionState.FAILED)
        saved = await self._actions.apply_outcome(action)
        if self._programs is not None:
            program = await self._programs.get_or_raise(saved.account_id)
            remaining_unknown = await self._actions.list_unknown(now=datetime.now(UTC), limit=100)
            program.unknown_open = bool(remaining_unknown)
            await self._programs.save(program, expected_state_version=program.state_version)
        return saved


class ListDueWarmupEpisodesQuery:
    def __init__(self, *, episodes: WarmupEpisodeRepository) -> None:
        self._episodes = episodes

    async def execute(self, *, now: datetime, limit: int) -> list[WarmupEpisode]:
        if limit <= 0 or limit > 100:
            raise WarmupUseCaseError("invalid_due_limit", limit=limit)
        await self._episodes.expire_stale(now=now)
        await self._episodes.recover_running(now=now)
        return await self._episodes.list_due(now=now, limit=limit)

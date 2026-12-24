"""Full approved warmup runtime on HitUp SQLite and Telegram API.

No method here selects an arbitrary RPC chain. Goals are resolved through the
scenario registry and admitted through the same domain/use-case contracts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from admin_sync import verify_account_status_via_api
from config import settings
from database import get_account_by_id
from executor import ActionExecutor
from ks_api.application.warmup.assignments import WarmupWorkAssignmentService
from ks_api.application.warmup.content import GetApprovedWarmupKnowledgeQuery
from ks_api.application.warmup.conversations import MarkWarmupOneShotCompleteUseCase
from ks_api.application.warmup.errors import WarmupUseCaseError
from ks_api.application.warmup.episodes import (
    AdmitWarmupActionUseCase,
    ApplyWarmupActionOutcomeUseCase,
    ListDueWarmupEpisodesQuery,
    MarkWarmupActionSubmittedUseCase,
    PlanWarmupEpisodeUseCase,
)
from ks_api.application.warmup.handoff import CompleteWarmupHandoffDrainUseCase
from ks_api.application.warmup.incidents import WarmupIncidentService
from ks_api.application.warmup.incoming import ApplyWarmupIncomingMessageUseCase
from ks_api.application.warmup.noop import MarkWarmupEpisodeNoopUseCase
from ks_api.application.warmup.observations import RecordWarmupTargetObservationUseCase
from ks_api.application.warmup.programs import (
    BeginWarmupHandoffUseCase,
    CompleteWarmupHandoffUseCase,
    DetachWarmupWorkUseCase,
    EnrollWarmupAccountUseCase,
    EvaluateWarmupReadinessUseCase,
)
from ks_api.application.warmup.reconcile import ReconcileWarmupUnknownActionUseCase
from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_api.domain.warmup.capabilities import WarmupCapabilityPolicy
from ks_api.domain.warmup.errors import WarmupTransitionError
from ks_api.domain.warmup.experiments import WarmupExperimentPolicy
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_api.domain.warmup.shared_posts import SharedPostPolicy, SharedPostState
from ks_dispatcher.warmup.coordinator import WorkAdmissionError, WorkPermit
from work_coordinator_durable import DurableAccountWorkCoordinator
from ks_core.schema.warmup import (
    ScenarioMode,
    ModelProfile,
    ModelRole,
    WarmupActionClass,
    WarmupActionOrigin,
    WarmupActionOutcome,
    WarmupEpisodeState,
    WarmupHealth,
    WarmupProgram,
    WarmupProgramState,
    WorkMode,
    WorkType,
)
from ks_core.warmup.models import (
    OpenAIPlanner,
    OpenAIWriter,
    WarmupModelSettings,
    WritingRequest,
    model_assignment_from_env,
)
from ks_core.warmup.scenarios import ScenarioDefinition, ScenarioRegistry
import ks_go_executor
from ks_go_client import KsGoClient, KsGoError
from telegram_client import TelegramAPIClient

logger = logging.getLogger(__name__)

FALLBACK_CHANNELS = (
    "@durov",
    "@telegram",
    "@pythonlib",
    "@habr_com",
    "@tproger",
    "@nplusone",
    "@pythonquestions",
    "@ru_python",
    "@pygen_ru",
    "@bookclubreading",
    "@booksyandex",
    "@booksaroundme",
)

from writing_policy import validate_writer_text
from warmup_sqlite import (
    WarmupActionRepository,
    WarmupSignalRepository,
    WarmupBehaviorPlanRepository,
    WarmupBehaviorProfileRepository,
    WarmupConversationRepository,
    WarmupEpisodeRepository,
    WarmupExperimentRepository,
    WarmupHandoffRepository,
    WarmupModelAssignmentRepository,
    WarmupOutboxRepository,
    WarmupProgramRepository,
    WarmupReadinessDecisionRepository,
    WarmupSubscriptionRepository,
    WarmupTargetObservationRepository,
    WarmupTargetRepository,
    WarmupWorkAssignmentRepository,
)


class FullWarmupRuntime:
    """Production runtime for the complete warmup domain."""

    def __init__(
        self,
        *,
        telegram: TelegramAPIClient | None = None,
        planner: OpenAIPlanner | None = None,
        writer: OpenAIWriter | None = None,
    ) -> None:
        self.telegram = telegram or TelegramAPIClient()
        self.programs = WarmupProgramRepository()
        self.domain = WarmupReadinessDomainService()
        self.outbox = WarmupOutboxRepository()
        self.episodes = WarmupEpisodeRepository()
        self.actions = WarmupActionRepository()
        self.handoffs = WarmupHandoffRepository()
        self.work_assignments = WarmupWorkAssignmentRepository()
        self.targets = WarmupTargetRepository()
        self.conversations = WarmupConversationRepository()
        self.observations = WarmupTargetObservationRepository()
        self.model_assignments = WarmupModelAssignmentRepository()
        self.subscriptions = WarmupSubscriptionRepository()
        self.behavior_plans = WarmupBehaviorPlanRepository()
        self.coordinator = DurableAccountWorkCoordinator()
        self.capabilities = WarmupCapabilityPolicy()
        self.scenarios = ScenarioRegistry()
        self.shared_posts = SharedPostPolicy()
        self.read_executor = ActionExecutor(self.telegram)
        self.read_executor._passive_only = True
        self._planner = planner
        self._writer = writer
        self._behavior_generator = BehaviorInstanceGenerator(
            seed_factory=lambda: secrets.randbits(64),
            id_factory=lambda: uuid.uuid4().hex,
        )
        self._experiment = WarmupExperimentPolicy(experiments=WarmupExperimentRepository())

    def _model_settings(self) -> WarmupModelSettings:
        return WarmupModelSettings(
            planner_api_key=settings.deepseek_api_key,
            writer_api_key=settings.deepseek_api_key,
        )

    def _fallback_profile(self, role: ModelRole) -> ModelProfile | None:
        model_settings = self._model_settings()
        if not model_settings.fallback_api_base_url or not model_settings.fallback_api_key:
            return None
        return ModelProfile(
            profile_id=f"fallback-{role.value}-v1",
            role=role,
            provider="openai-compatible-fallback",
            model=model_settings.fallback_model,
            options={"temperature": 0.2 if role == ModelRole.PLANNER else 0.8},
            prompt_version=f"{role.value}-fallback-v1",
            schema_version=f"{role.value}-fallback-schema-v1",
            timeout_seconds=model_settings.fallback_timeout_seconds,
        )

    def _planner_client(self) -> OpenAIPlanner:
        if self._planner is None:
            profile = model_assignment_from_env(self._model_settings()).planner
            self._planner = OpenAIPlanner(
                profile=profile,
                base_url=settings.planner_api_base_url if hasattr(settings, "planner_api_base_url") else "https://api.deepseek.com",
                api_key=settings.deepseek_api_key,
                fallback_profile=self._fallback_profile(ModelRole.PLANNER),
                fallback_base_url=self._model_settings().fallback_api_base_url,
                fallback_api_key=self._model_settings().fallback_api_key.get_secret_value() if self._model_settings().fallback_api_key else None,
            )
        return self._planner

    def _writer_client(self) -> OpenAIWriter:
        if self._writer is None:
            profile = model_assignment_from_env(self._model_settings()).writer
            self._writer = OpenAIWriter(
                profile=profile,
                base_url=settings.writer_api_base_url if hasattr(settings, "writer_api_base_url") else "https://api.deepseek.com",
                api_key=settings.deepseek_api_key,
                fallback_profile=self._fallback_profile(ModelRole.WRITER),
                fallback_base_url=self._model_settings().fallback_api_base_url,
                fallback_api_key=self._model_settings().fallback_api_key.get_secret_value() if self._model_settings().fallback_api_key else None,
            )
        return self._writer

    def _enroll(self) -> EnrollWarmupAccountUseCase:
        return EnrollWarmupAccountUseCase(
            programs=self.programs,
            domain=self.domain,
            outbox=self.outbox,
            behavior_generator=self._behavior_generator,
            behavior_profiles=WarmupBehaviorProfileRepository(),
        )

    async def _ensure_program(self, account_id: int) -> WarmupProgram:
        legacy = False
        if settings.warmup_enforce_enrollment_at:
            cutoff = datetime.fromisoformat(settings.warmup_enforce_enrollment_at)
            account = get_account_by_id(account_id)
            created_at = None
            if account and account.get("created_at"):
                created_at = datetime.fromisoformat(account["created_at"])
            legacy = created_at is None or created_at < cutoff
        return await self._enroll().execute(account_id=account_id, legacy=legacy)

    def _evaluate(self) -> EvaluateWarmupReadinessUseCase:
        return EvaluateWarmupReadinessUseCase(
            programs=self.programs,
            domain=self.domain,
            outbox=self.outbox,
            decisions=WarmupReadinessDecisionRepository(),
        )

    async def _handoff(
        self,
        program: WarmupProgram,
        *,
        order_active: bool,
        work_id: int | None,
        now: datetime,
    ) -> WarmupProgram:
        mode = WorkMode(settings.warmup_order_coexistence.lower())
        if mode == WorkMode.PASSIVE_SHARED and not settings.warmup_passive_shared_enabled:
            mode = WorkMode.EXCLUSIVE

        if not order_active:
            had_work = program.work_id is not None
            if had_work:
                await self.coordinator.yield_work_pending(
                    account_id=program.account_id,
                    request_id=f"order:{program.work_id}",
                )
                program = await DetachWarmupWorkUseCase(
                    programs=self.programs,
                    domain=self.domain,
                    outbox=self.outbox,
                    work_assignments=self.work_assignments,
                ).execute(account_id=program.account_id, now=now)
                await self.coordinator.detach(account_id=program.account_id, work_fence=program.work_fence)
            return program

        if mode == WorkMode.EXCLUSIVE:
            if program.work_id is None or program.state.value == "attaching":
                program = await self._attach(program, mode=mode, work_id=work_id, now=now)
            await self.coordinator.attach(
                account_id=program.account_id,
                work_id=program.work_id,
                work_type=WorkType.ORDER,
                work_mode=mode,
                work_fence=program.work_fence,
            )
            await self.coordinator.mark_work_pending(
                account_id=program.account_id,
                work_fence=program.work_fence,
                request_id=f"order:{program.work_id}",
            )
            return program

        if program.work_id is None:
            program = await self._attach(program, mode=mode, work_id=work_id, now=now)
        await self.coordinator.attach(
            account_id=program.account_id,
            work_id=program.work_id,
            work_type=WorkType.ORDER,
            work_mode=mode,
            work_fence=program.work_fence,
        )
        await self.coordinator.mark_work_pending(
            account_id=program.account_id,
            work_fence=program.work_fence,
            request_id=f"order:{program.work_id}",
        )
        return program

    async def _attach(self, program: WarmupProgram, *, mode: WorkMode, work_id: int, now: datetime) -> WarmupProgram:
        await self._evaluate().execute(account_id=program.account_id, now=now)
        if program.state.value != "attaching":
            await BeginWarmupHandoffUseCase(
                programs=self.programs,
                domain=self.domain,
                outbox=self.outbox,
                handoffs=self.handoffs,
            ).execute(
                account_id=program.account_id,
                work_id=work_id,
                work_type=WorkType.ORDER,
                work_mode=mode,
                now=now,
            )
        handoff = await self.handoffs.get_active(program.account_id)
        if handoff is None:
            raise WarmupTransitionError("handoff_missing", account_id=program.account_id)
        await CompleteWarmupHandoffDrainUseCase(
            programs=self.programs,
            handoffs=self.handoffs,
            actions=self.actions,
            episodes=self.episodes,
        ).execute(account_id=program.account_id, handoff_uuid=handoff.handoff_uuid)
        return await CompleteWarmupHandoffUseCase(
            programs=self.programs,
            domain=self.domain,
            outbox=self.outbox,
            handoffs=self.handoffs,
            work_assignments=self.work_assignments,
        ).execute(account_id=program.account_id, handoff_uuid=handoff.handoff_uuid, now=now)

    async def warmup_account(self, account_id: int) -> None:
        """Run health/work admission and one current planning cycle."""
        account = get_account_by_id(account_id)
        if account is None:
            return
        program = await self._ensure_program(account_id)
        if (account.get("provider") or "").lower() == "ks_go":
            api_problem = await self._ks_go_status(account)
        else:
            api_problem = await verify_account_status_via_api(account["session_id"])
        if api_problem and api_problem.get("degraded"):
            program.health = WarmupHealth.DEGRADED
            program.evidence_fresh = False
            await self.programs.save(program, expected_state_version=program.state_version)
            return
        if (
            api_problem
            and not api_problem.get("reason")
            and program.state == WarmupProgramState.INCIDENT_HOLD
            and program.work_mode == WorkMode.NO_WORK
            and not program.unknown_open
            and program.close_cause.value == "no_close"
        ):
            # Fresh healthy evidence allows a held program to resume after spamblock expiry.
            program.health = WarmupHealth.HEALTHY
            program.evidence_fresh = True
            baseline = self.domain.recover_to_baseline(program, datetime.now(UTC))
            recovered = self.domain.finish_incident_without_work(baseline, datetime.now(UTC))
            program = await self.programs.save(
                recovered,
                expected_state_version=recovered.state_version,
            )
            logger.info("resumed warmup after incident for account %s", account_id)

        if settings.warmup_only_enroll and api_problem and (
            api_problem.get("reserved_for") is not None or api_problem.get("status") not in (None, 0)
        ):
            logger.info(f"Skipping account {account_id}: warmup-only enrollment rejects work/reservation")
            return
        if api_problem and api_problem.get("reason") and not api_problem.get("passive_only"):
            await WarmupIncidentService(
                programs=self.programs,
                domain=self.domain,
                outbox=self.outbox,
            ).apply(
                account_id=account_id,
                kind="deleted" if api_problem.get("deleted") else "frozen",
            )
            return

        now = datetime.now(UTC)
        if program.health != WarmupHealth.HEALTHY or not program.evidence_fresh:
            program.health = WarmupHealth.HEALTHY
            program.evidence_fresh = True
            program = await self.programs.save(program, expected_state_version=program.state_version)

        if not settings.warmup_full_logic_enabled:
            return
        order_active = bool(api_problem and api_problem.get("passive_only"))
        program = await self._handoff(
            program,
            order_active=order_active,
            work_id=(api_problem or {}).get("work_id") if order_active else None,
            now=now,
        )
        if not order_active and not settings.warmup_passive_enabled and not settings.warmup_community_enabled:
            return
        if order_active and program.work_mode == WorkMode.EXCLUSIVE:
            return
        if order_active and not settings.warmup_passive_shared_enabled:
            return
        await self._plan_next(account_id=account_id, now=now)
        await self.run_due(account_id=account_id, now=now)

    @staticmethod
    async def _ks_go_status(account: dict[str, Any]) -> dict[str, Any] | None:
        try:
            async with KsGoClient() as client:
                data = await client.get_account(int(account["session_id"]))
        except (KsGoError, ValueError):
            return {"reason": "ks_go_unavailable", "degraded": True, "status": None}
        if data is None:
            return {"reason": "ks_go_account_not_found", "deleted": True, "status": None}
        if data.get("deleted_at"):
            return {"reason": "ks_go_deleted", "deleted": True, "status": None}
        if data.get("frozen"):
            return {"reason": "ks_go_frozen", "frozen": True, "status": None}
        spamblock = data.get("spamblock_type")
        if spamblock and spamblock != "none":
            return {"reason": f"ks_go_spamblock:{spamblock}", "status": None}
        status = str(data.get("status") or "").lower()
        if status not in {"active", "accountstatus.active"}:
            return {"reason": f"ks_go_status:{status}", "status": None}
        return {"reason": None, "passive_only": False, "reserved_for": None, "status": 0}

    @staticmethod
    def _episode_window() -> timedelta:
        """Episode must survive at least one full scheduler cycle plus margin."""
        interval = timedelta(seconds=int(settings.scheduler_check_interval))
        return interval + timedelta(minutes=30)

    async def _scenario_mode(self, account_id: int) -> ScenarioMode:
        program = await self.programs.get_by_account_id(account_id)
        if program is not None and program.work_mode == WorkMode.PASSIVE_SHARED:
            return ScenarioMode.PASSIVE_SHARED
        if not settings.warmup_passive_enabled:
            return ScenarioMode.COMMUNITY
        targets = await self.targets.list_eligible(account_id=account_id)
        joined = [t for t in targets if t.membership == "joined"]
        return ScenarioMode.PASSIVE if len(joined) < 2 else ScenarioMode.COMMUNITY

    async def _verify_channels(self, account_id: int, usernames: list[str]) -> list[dict[str, Any]]:
        """Resolve candidates and preserve stable Telegram peer identity."""
        account = get_account_by_id(account_id)
        verified: list[dict[str, Any]] = []
        if account is None or (account.get("provider") or "").lower() != "ks_go":
            for username in usernames:
                if username:
                    peer_id = int.from_bytes(
                        hashlib.sha256(username.lower().encode()).digest()[:8], "big"
                    ) % 1_000_000_000
                    verified.append({"username": username, "peer_id": peer_id, "peer_type": "channel"})
            return verified
        async with KsGoClient() as client:
            for username in usernames:
                if not username:
                    continue
                channel = await client.resolve_channel(int(account["session_id"]), username)
                if channel and channel.get("id") is not None:
                    verified.append(
                        {
                            "username": username,
                            "peer_id": int(channel["id"]),
                            "peer_type": "channel",
                            "linked_chat_id": channel.get("linked_chat_id"),
                        }
                    )
                else:
                    logger.info("rejected non-existent channel %s for %s", username, account_id)
        return verified

    async def _ensure_targets(self, account_id: int, program) -> list:
        """Discover resolvable channels without sharing them across accounts."""
        targets = await self.targets.list_eligible(account_id=account_id)
        joined = [item for item in targets if item.membership == "joined"]
        if len(joined) >= 2 or len(targets) >= 2:
            return targets
        occupied = await self.targets.reserved_usernames(exclude_account_id=account_id)
        instance = await WarmupBehaviorProfileRepository().get_by_id(program.behavior_id)
        interests = list(instance.primary_interests[:2]) if instance else ["technology"]
        found: list[str] = []
        try:
            from search_agent import SearchAgent

            results = await SearchAgent().find_relevant_chats(
                {"generated_name": "warmup", "interests": interests},
                limit=3,
                account_id=account_id,
            )
            found = [(item.get("chat_username") or "").strip() for item in results]
        except Exception as exc:
            logger.warning("target discovery failed for %s: %s", account_id, type(exc).__name__)

        available = [
            name for name in found if name and name.lstrip("@").lower() not in occupied
        ]
        verified = await self._verify_channels(account_id, available)
        if not verified:
            offset = account_id % len(FALLBACK_CHANNELS)
            rotated = list(FALLBACK_CHANNELS[offset:] + FALLBACK_CHANNELS[:offset])
            available_fallback = [
                name for name in rotated if name.lstrip("@").lower() not in occupied
            ]
            verified = (await self._verify_channels(account_id, available_fallback))[:2]
            logger.info("fallback channels for account %s: %s", account_id, verified)
        else:
            logger.info("discovered %s verified channels for account %s", len(verified), account_id)

        from ks_core.schema.warmup import WarmupTarget

        for candidate in verified:
            try:
                await self.targets.upsert(
                    WarmupTarget(
                        account_id=account_id,
                        peer_id=candidate["peer_id"],
                        peer_type=candidate["peer_type"],
                        linked_chat_id=candidate.get("linked_chat_id"),
                        username=candidate["username"],
                        status="ELIGIBLE",
                        language="ru",
                        topics=interests,
                        discussion_allowed=False,
                        membership="not_joined",
                        created_at=datetime.now(UTC),
                        updated_at=datetime.now(UTC),
                    )
                )
            except sqlite3.IntegrityError:
                # Another account reserved this channel concurrently; skip it.
                logger.info("channel already reserved: %s", candidate["username"])
        return await self.targets.list_eligible(account_id=account_id)

    def _target_dict(self, target) -> dict[str, Any]:
        return {
            "target_id": target.id,
            "peer_id": target.peer_id,
            "peer_type": target.peer_type,
            "username": target.username,
            "topics": target.topics,
            "language": target.language,
            "membership": target.membership,
            "discussion_allowed": target.discussion_allowed,
            "linked_chat_id": target.linked_chat_id,
        }

    async def _plan_next(self, *, account_id: int, now: datetime) -> None:
        program = await self.programs.get_or_raise(account_id)
        if settings.warmup_readiness_enforce:
            await self._evaluate().execute(account_id=account_id, now=now)
            program = await self.programs.get_or_raise(account_id)
            self.domain.assert_eligible(program, now)
        current_targets = await self.targets.list_eligible(account_id=account_id)
        fresh_account = not any(item.membership == "joined" for item in current_targets)
        open_episodes = await self.episodes.list_open(account_id)
        if any(episode.goal == "join_target" for episode in open_episodes):
            logger.debug("skip planning for %s: join episode already open", account_id)
            return
        latest = await self.behavior_plans.latest(program.behavior_id)
        if latest and latest.not_before > now and not fresh_account:
            return
        epoch = (latest.plan_epoch + 1) if latest else 1
        instance = await WarmupBehaviorProfileRepository().get_by_id(program.behavior_id)
        if instance is None:
            raise WarmupTransitionError("behavior_profile_missing", account_id=account_id)
        behavior = self._behavior_generator.replan(instance, plan_epoch=epoch, now=now)
        await self.behavior_plans.create(behavior)
        goal = {
            "review_target": "evaluate_target",
            "community_question": "contribute_discussion",
        }.get(behavior.goal, behavior.goal)
        targets = await self._ensure_targets(account_id, program)
        joined = [item for item in targets if item.membership == "joined"]
        candidates = [item for item in targets if item.membership == "not_joined"]
        if len(joined) < 2 and candidates:
            goal = "join_target"
            target = self._target_dict(candidates[0])
        elif goal == "join_target" and candidates:
            target = self._target_dict(candidates[0])
        elif goal == "join_target":
            goal = "read_updates"
            eligible = joined or targets
            target = self._target_candidate(eligible, behavior.behavior_id, epoch)
        else:
            eligible = joined or targets
            target = self._target_candidate(eligible, behavior.behavior_id, epoch)
        if goal in {"join_target", "leave_target"} and target is not None:
            pass
        elif goal == "rest" or target is None:
            episode = await PlanWarmupEpisodeUseCase(
                programs=self.programs,
                episodes=self.episodes,
                planner=self._planner_client(),
                experiment=self._experiment,
            ).execute(
                account_id=account_id,
                goal="rest",
                planned_start=behavior.not_before,
                planned_end=behavior.not_before + timedelta(minutes=5),
                expected_work_fence=program.work_fence,
                target=target or {},
                operation_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{behavior.behavior_id}:{epoch}")),
            )
            await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                episode_uuid=episode.episode_uuid,
                reason="rest_or_no_eligible_target",
            )
            return

        planned_start = now if goal in {"join_target", "leave_target"} else behavior.not_before
        await self._plan_episode_or_noop(
            account_id=account_id,
            goal=goal,
            planned_start=planned_start,
            planned_end=planned_start + self._episode_window(),
            expected_work_fence=program.work_fence,
            target=target,
            operation_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{behavior.behavior_id}:{epoch}")),
            mode_override=(
                ScenarioMode.PASSIVE
                if goal in {"join_target", "leave_target"}
                else await self._scenario_mode(account_id)
            ),
        )

    async def _plan_episode_or_noop(self, **kwargs):
        try:
            return await PlanWarmupEpisodeUseCase(
                programs=self.programs,
                episodes=self.episodes,
                planner=self._planner_client(),
                experiment=self._experiment,
            ).execute(**kwargs)
        except WarmupUseCaseError as exc:
            if exc.reason_code not in {"planner_abstain", "scenario_not_allowed"}:
                raise
            episode = await PlanWarmupEpisodeUseCase(
                programs=self.programs,
                episodes=self.episodes,
                planner=self._planner_client(),
                experiment=self._experiment,
            ).execute(
                **{**kwargs, "goal": "rest"},
            )
            await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                episode_uuid=episode.episode_uuid,
                reason=exc.reason_code,
            )
            return episode

    def _target_candidate(self, targets, behavior_id: str, epoch: int) -> dict[str, Any] | None:
        if not targets:
            return None
        ordered = sorted(targets, key=lambda item: (item.peer_id, item.id or 0))
        index = int.from_bytes(hashlib.sha256(f"{behavior_id}:{epoch}".encode()).digest()[:4], "big") % len(ordered)
        target = ordered[index]
        return {
            "target_id": target.id,
            "peer_id": target.peer_id,
            "peer_type": target.peer_type,
            "username": target.username,
            "topics": target.topics,
            "language": target.language,
            "discussion_allowed": target.discussion_allowed,
            "linked_chat_id": target.linked_chat_id,
            "membership": target.membership,
        }

    async def run_due(self, *, account_id: int, now: datetime | None = None) -> None:
        current = now or datetime.now(UTC)
        try:
            await self._poll_subscriptions(account_id=account_id, now=current)
        except Exception as exc:
            # Ingest failures must never block already-due episodes.
            logger.warning("subscription ingest failed for %s: %s", account_id, type(exc).__name__)
        due = await ListDueWarmupEpisodesQuery(episodes=self.episodes).execute(now=current, limit=10)
        for episode in due:
            if episode.account_id != account_id:
                continue
            await self._run_episode(episode.episode_uuid, now=current)

    async def _run_episode(self, episode_uuid: str, *, now: datetime) -> None:
        episode = await self.episodes.get_or_raise(episode_uuid)
        if episode.state not in {WarmupEpisodeState.SCHEDULED, WarmupEpisodeState.ADMITTED}:
            return
        if episode.planned_start > now:
            # Never run an episode early, including direct/manual execution.
            return
        previous_state = episode.state
        episode.state = WarmupEpisodeState.RUNNING
        episode.updated_at = now
        episode = await self.episodes.transition(episode, expected_state=previous_state)
        stored_mode = (episode.target or {}).get("_scenario_mode")
        if stored_mode:
            mode = ScenarioMode(stored_mode)
        elif episode.coexistence_policy == WorkMode.PASSIVE_SHARED:
            mode = ScenarioMode.PASSIVE_SHARED
        elif settings.warmup_community_enabled:
            mode = ScenarioMode.COMMUNITY
        else:
            mode = ScenarioMode.PASSIVE
        definition = self.scenarios.resolve(episode.goal, mode)
        if definition is None:
            await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                episode_uuid=episode_uuid,
                reason="scenario_not_allowed",
            )
            return

        target = await self._fresh_target(episode.target, account_id=episode.account_id)
        if target.get("context_stale") or not self._preconditions(definition, target):
            await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                episode_uuid=episode_uuid,
                reason="context_or_knowledge_missing",
            )
            return

        if definition.action_class == WarmupActionClass.BG_POST_COMMENT and await self.conversations.is_one_shot_complete(
            account_id=episode.account_id,
            peer_id=target["peer_id"],
            root_message_id=target["message_id"],
        ):
            await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                episode_uuid=episode_uuid,
                reason="one_shot_complete",
            )
            return

        if definition.requires_knowledge:
            try:
                knowledge = await GetApprovedWarmupKnowledgeQuery(
                    knowledge=__import__("warmup_sqlite").WarmupKnowledgeRepository()
                ).execute(
                    topic=(target.get("topics") or ["general"])[0],
                    locale=target.get("language") or "ru",
                    now=now,
                )
                target = {
                    **target,
                    "knowledge": {
                        "id": knowledge.id,
                        "version": knowledge.version,
                        "content": knowledge.content,
                        "applicability": knowledge.applicability,
                        "source_ref": knowledge.source_ref,
                    },
                }
            except Exception:
                await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                    episode_uuid=episode_uuid,
                    reason="approved_knowledge_missing",
                )
                return

        text = None
        if definition.requires_writer:
            request = WritingRequest(
                request_id=episode_uuid,
                goal=episode.goal,
                context_hash=self._context_hash(target, episode.goal, episode.work_fence),
                snapshot=target,
                style="plain",
            )
            text = await self._writer_client().write(request)
            if text is None:
                await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                    episode_uuid=episode_uuid,
                    reason="writer_abstain",
                )
                return
            text = validate_writer_text(
                text, language=target.get("language"), goal=episode.goal
            )
            if text is None or await self.actions.text_used(account_id=episode.account_id, text=text):
                await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                    episode_uuid=episode_uuid,
                    reason="writer_content_rejected",
                )
                return

        # Revalidate immutable context after writer, before any mutation.
        refreshed = await self._fresh_target(episode.target, account_id=episode.account_id)
        if definition.requires_writer and refreshed.get("message_id") != target.get("message_id"):
            await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                episode_uuid=episode_uuid,
                reason="stale_context_after_writer",
            )
            return

        request_id = f"{episode_uuid}:{definition.scenario_id}"
        action = await AdmitWarmupActionUseCase(
            programs=self.programs,
            episodes=self.episodes,
            actions=self.actions,
            capabilities=self.capabilities,
        ).execute(
            episode_uuid=episode_uuid,
            request_id=request_id,
            action_class=definition.action_class,
            target=target,
            payload={"text": text} if text else {},
            context_hash=self._context_hash(target, episode.goal, episode.work_fence),
            not_before=episode.planned_start,
            deadline=episode.planned_end,
            expected_work_fence=episode.work_fence,
            now=datetime.now(UTC),
        )
        request_id = action.request_id
        if action.outcome == WarmupActionOutcome.UNKNOWN:
            # Keep the episode open: UNKNOWN must be reconciled, never retried blind.
            return
        if action.outcome in {
            WarmupActionOutcome.SUCCEEDED,
            WarmupActionOutcome.RECONCILED_SUCCESS,
            WarmupActionOutcome.FAILED,
            WarmupActionOutcome.RECONCILED_FAILED,
        }:
            # A replayed terminal action must still close its episode.
            if definition.action_class == WarmupActionClass.BG_JOIN and action.outcome in {
                WarmupActionOutcome.FAILED,
                WarmupActionOutcome.RECONCILED_FAILED,
            }:
                await self._reject_target(episode, target)
            succeeded = action.outcome in {
                WarmupActionOutcome.SUCCEEDED,
                WarmupActionOutcome.RECONCILED_SUCCESS,
            }
            episode.state = WarmupEpisodeState.COMPLETED if succeeded else WarmupEpisodeState.FAILED
            episode.reason = "replayed_terminal_action"
            episode.updated_at = datetime.now(UTC)
            await self.episodes.transition(episode, expected_state=WarmupEpisodeState.RUNNING)
            return

        if mode == ScenarioMode.PASSIVE_SHARED:
            try:
                await self.coordinator.plan_background(
                    account_id=episode.account_id,
                    request_id=request_id,
                    action_class=definition.action_class,
                    work_fence=episode.work_fence,
                )
                await self.coordinator.admit_background(
                    account_id=episode.account_id,
                    request_id=request_id,
                    work_fence=episode.work_fence,
                )
            except WorkAdmissionError as exc:
                await MarkWarmupEpisodeNoopUseCase(episodes=self.episodes).execute(
                    episode_uuid=episode_uuid,
                    reason=f"work_admission:{exc.reason_code}",
                )
                return

        if action.state.value == "submitted":
            await self._apply_outcome(
                request_id=request_id,
                outcome=WarmupActionOutcome.UNKNOWN,
                result=None,
                task_error={"type": "submit_outcome_missing"},
            )
            return

        await MarkWarmupActionSubmittedUseCase(actions=self.actions).execute(
            request_id=request_id,
            ks_go_task_uuid=None,
        )
        try:
            result = await self._execute_action(
                action_class=definition.action_class,
                account_id=episode.account_id,
                target=target,
                text=text,
                request_id=request_id,
            )
        except (httpx.HTTPError, TimeoutError) as exc:
            await self._apply_outcome(
                request_id=request_id,
                outcome=WarmupActionOutcome.UNKNOWN,
                result=None,
                task_error={"type": type(exc).__name__, "message": str(exc)},
            )
            if mode == ScenarioMode.PASSIVE_SHARED:
                await self.coordinator.complete_permit(
                    __import__("ks_dispatcher.warmup.coordinator", fromlist=["WorkPermit"]).WorkPermit(
                        account_id=episode.account_id,
                        request_id=request_id,
                        origin="warmup_shared",
                        work_fence=episode.work_fence,
                        snapshot_epoch=0,
                    )
                )
            return
        except Exception as exc:
            await self._apply_outcome(
                request_id=request_id,
                outcome=WarmupActionOutcome.FAILED,
                result=None,
                task_error={"type": type(exc).__name__, "message": str(exc)},
            )
            if mode == ScenarioMode.PASSIVE_SHARED:
                await self.coordinator.complete_permit(
                    __import__("ks_dispatcher.warmup.coordinator", fromlist=["WorkPermit"]).WorkPermit(
                        account_id=episode.account_id,
                        request_id=request_id,
                        origin="warmup_shared",
                        work_fence=episode.work_fence,
                        snapshot_epoch=0,
                    )
                )
            return

        task_uuid = result.get("_ks_go_task_uuid")
        if task_uuid:
            await MarkWarmupActionSubmittedUseCase(actions=self.actions).execute(
                request_id=request_id,
                ks_go_task_uuid=str(task_uuid),
            )
        outcome = self._outcome_for_result(result)
        await self._apply_outcome(
            request_id=request_id,
            outcome=outcome,
            result=result,
            task_error=result if result.get("error") else None,
        )
        if outcome != WarmupActionOutcome.SUCCEEDED and definition.action_class == WarmupActionClass.BG_JOIN:
            await self._reject_target(episode, target)

        if outcome == WarmupActionOutcome.SUCCEEDED:
            if definition.action_class == WarmupActionClass.BG_JOIN and target.get("target_id") and not target.get("linked_chat_id"):
                joined_target = await self.targets.get_by_peer(
                    account_id=episode.account_id,
                    peer_type=target.get("peer_type", "channel"),
                    peer_id=int(target["peer_id"]),
                )
                if result.get("joined") or result.get("already_member"):
                    joined_target.membership = "joined"
                    joined_target.status = "ELIGIBLE"
                elif result.get("request_pending"):
                    joined_target.membership = "join_pending"
                    joined_target.status = "PENDING"
                joined_target.updated_at = datetime.now(UTC)
                await self.targets.upsert(joined_target)
                logger.info(
                    "joined target %s for account %s",
                    joined_target.username,
                    episode.account_id,
                )
            if definition.action_class == WarmupActionClass.BG_READ and target.get("target_id"):
                await RecordWarmupTargetObservationUseCase(observations=self.observations).execute(
                    account_id=episode.account_id,
                    target_id=target["target_id"],
                    context={"goal": episode.goal, "result": result},
                    observed_at=datetime.now(UTC),
                )
            if definition.action_class in {WarmupActionClass.BG_DIALOG_TURN, WarmupActionClass.BG_FREE_CHAT}:
                await self.conversations.record_outgoing(
                    account_id=episode.account_id,
                    peer_id=target["peer_id"],
                    topic_id=target.get("topic_id"),
                    root_message_id=target.get("thread_root_id") or target.get("incoming_message_id") or target["message_id"],
                    thread_epoch=max(1, episode.work_fence),
                    outgoing_message_id=result.get("message_id"),
                    context=target,
                )
            if definition.action_class == WarmupActionClass.BG_POST_COMMENT:
                await MarkWarmupOneShotCompleteUseCase(conversations=self.conversations).execute(
                    account_id=episode.account_id,
                    peer_id=target["peer_id"],
                    topic_id=target.get("topic_id"),
                    root_message_id=target["message_id"],
                    thread_epoch=max(1, episode.work_fence),
                    outgoing_message_id=result.get("message_id"),
                    context=target,
                )
        if mode == ScenarioMode.PASSIVE_SHARED:
            await self.coordinator.complete_permit(
                __import__("ks_dispatcher.warmup.coordinator", fromlist=["WorkPermit"]).WorkPermit(
                    account_id=episode.account_id,
                    request_id=request_id,
                    origin="warmup_shared",
                    work_fence=episode.work_fence,
                    snapshot_epoch=0,
                )
            )
        episode.state = WarmupEpisodeState.COMPLETED if outcome == WarmupActionOutcome.SUCCEEDED else WarmupEpisodeState.FAILED
        episode.reason = result.get("error")
        episode.updated_at = datetime.now(UTC)
        await self.episodes.transition(episode, expected_state=WarmupEpisodeState.RUNNING)

    async def _reject_target(self, episode, target: dict[str, Any]) -> None:
        """Mark a target unusable after a failed join so it is not retried."""
        if not target.get("target_id"):
            return
        try:
            rejected = await self.targets.get_by_peer(
                account_id=episode.account_id,
                peer_type=target.get("peer_type", "channel"),
                peer_id=int(target["peer_id"]),
            )
            rejected.status = "REJECTED"
            rejected.updated_at = datetime.now(UTC)
            await self.targets.upsert(rejected)
            logger.info("rejected target %s for account %s", rejected.username, episode.account_id)
        except Exception:
            logger.warning("failed to mark rejected target for %s", episode.account_id)

    @staticmethod
    def _outcome_for_result(result: dict[str, Any]) -> WarmupActionOutcome:
        error_type = result.get("error_type")
        error_text = str(result.get("error", "")).lower()
        if error_type in {"TIMEOUT", "NETWORK", "HTTP_ERROR"} or any(
            token in error_text for token in ("timed out", "timeout", "network", "connection")
        ):
            return WarmupActionOutcome.UNKNOWN
        return WarmupActionOutcome.FAILED if result.get("error") else WarmupActionOutcome.SUCCEEDED

    async def _apply_outcome(self, **kwargs):
        action = await ApplyWarmupActionOutcomeUseCase(actions=self.actions, programs=self.programs).execute(**kwargs)
        await self.outbox.create(
            aggregate_id=str(action.account_id),
            revision=int(action.updated_at.timestamp()) if action.updated_at else 0,
            event_type="warmup.action.outcome",
            payload={
                "request_id": action.request_id,
                "outcome": action.outcome.value,
                "state": action.state.value,
            },
            dedup_key=f"warmup:action:{action.request_id}:{action.outcome.value}",
        )
        return action

    def _preconditions(self, definition: ScenarioDefinition, target: dict[str, Any]) -> bool:
        if not target.get("peer_id"):
            return False
        if definition.requires_incoming and not target.get("incoming_message_id") and not target.get("subscription_id"):
            return False
        if definition.requires_topic and target.get("topic_id") is None:
            return False
        if definition.action_class in {
            WarmupActionClass.BG_POST_COMMENT,
            WarmupActionClass.BG_REACTION,
            WarmupActionClass.BG_VOTE,
            WarmupActionClass.BG_BOT_BUTTON,
        } and not target.get("message_id"):
            return False
        if definition.action_class in {
            WarmupActionClass.BG_POST_COMMENT,
            WarmupActionClass.BG_FREE_CHAT,
            WarmupActionClass.BG_DIALOG_TURN,
            WarmupActionClass.BG_REACTION,
        }:
            if target.get("peer_type") != "channel":
                return False
            if target.get("membership") != "joined" or not target.get("discussion_allowed", False):
                return False
            if target.get("slowmode_seconds", 0) > 0:
                return False
        if definition.goal == "answer_question":
            question_text = str(target.get("text", "")).strip()
            if not target.get("question") and not question_text.endswith("?"):
                return False
        if definition.action_class == WarmupActionClass.BG_BOT_BUTTON:
            if not target.get("bot_whitelisted") or not target.get("button_data"):
                return False
        if definition.action_class == WarmupActionClass.BG_VOTE and not target.get("option"):
            return False
        return True

    async def _fresh_target(self, target: dict[str, Any], *, account_id: int) -> dict[str, Any]:
        fresh = dict(target)
        if not fresh.get("username"):
            return fresh
        account = get_account_by_id(account_id)
        if account is None:
            return fresh
        if (account.get("provider") or "").lower() == "ks_go":
            try:
                async with KsGoClient() as client:
                    messages = await client.get_chat_history(
                        int(account["session_id"]), fresh["username"], limit=20
                    )
            except KsGoError:
                return fresh
            if not fresh.get("linked_chat_id") and fresh.get("peer_type") == "channel":
                try:
                    async with KsGoClient() as client:
                        channel = await client.resolve_channel(
                            int(account["session_id"]), fresh["username"]
                        )
                except (KsGoError, httpx.HTTPError):
                    channel = None
                linked_chat_id = (
                    int(channel["linked_chat_id"])
                    if channel and channel.get("linked_chat_id")
                    else None
                )
                if linked_chat_id:
                    fresh["linked_chat_id"] = linked_chat_id
                    if fresh.get("target_id"):
                        try:
                            stored = await self.targets.get_by_peer(
                                account_id=account_id,
                                peer_type=fresh.get("peer_type", "channel"),
                                peer_id=int(fresh["peer_id"]),
                            )
                            if stored.linked_chat_id != linked_chat_id:
                                stored.linked_chat_id = linked_chat_id
                                stored.updated_at = datetime.now(UTC)
                                await self.targets.upsert(stored)
                        except Exception:
                            logger.warning(
                                "failed to persist linked_chat_id for %s", account_id
                            )
            if fresh.get("linked_chat_id"):
                async with KsGoClient() as client:
                    dialogs = await client.list_dialogs(int(account["session_id"]))
                    linked_dialog = next(
                        (
                            dialog
                            for dialog in dialogs
                            if (dialog.get("target") or {}).get("peer", {}).get("id")
                            == int(fresh["linked_chat_id"])
                        ),
                        None,
                    )
                    is_member = bool(
                        linked_dialog and (linked_dialog.get("status") or {}).get("kind") == "member"
                    )
                    fresh["discussion_allowed"] = is_member
                    if linked_dialog:
                        linked_peer = (linked_dialog.get("target") or {}).get("peer") or {}
                        fresh["linked_chat_access_hash"] = linked_peer.get("access_hash")
                        if is_member and linked_peer.get("access_hash"):
                            details = await client.run_task(
                                int(account["session_id"]),
                                "getFullChannel",
                                {
                                    "target": {
                                        "peer": {
                                            "id": int(fresh["linked_chat_id"]),
                                            "type": "channel",
                                            "access_hash": linked_peer["access_hash"],
                                        }
                                    }
                                },
                                timeout=120,
                            )
                            raw = (details.get("result") or {}).get("channel", {}).get("raw") or {}
                            for field in ("banned_rights", "default_banned_rights"):
                                rights = raw.get(field) or {}
                                if rights.get("send_plain") or rights.get("send_messages"):
                                    fresh["discussion_allowed"] = False
                                    fresh["discussion_block_reason"] = f"{field}:text_restricted"
            requested_id = fresh.get("message_id")
            if requested_id is not None:
                selected = next(
                    (message for message in messages if message.get("id") == requested_id),
                    None,
                )
                if selected is None:
                    fresh["context_stale"] = True
                    return fresh
                fresh.update(
                    {
                        "message_id": selected.get("id"),
                        "text": str(selected.get("text") or selected.get("message") or "")[:280],
                        "date": selected.get("date"),
                    }
                )
            elif messages:
                latest = max(messages, key=lambda item: item.get("id") or 0)
                fresh.update(
                    {
                        "message_id": latest.get("id"),
                        "text": str(latest.get("text") or latest.get("message") or "")[:280],
                        "date": latest.get("date"),
                    }
                )
            return fresh
        peer = await self.telegram.resolve_peer(account["session_id"], fresh["username"])
        dialog = await self.telegram.get_peer_dialog(account["session_id"], peer)
        dialog_data = dialog.get("dialog", dialog)
        if dialog_data.get("kicked") or dialog_data.get("left"):
            fresh["membership"] = "left"
        else:
            fresh["membership"] = "joined"
        if "can_send_messages" in dialog_data:
            fresh["discussion_allowed"] = bool(dialog_data["can_send_messages"])
        history = await self.telegram.get_chat_history(account["session_id"], peer, limit=1)
        if history.get("error"):
            return fresh
        messages = self.read_executor._parse_chat_messages(history.get("result", history))
        if messages:
            latest = max(messages, key=lambda item: item.get("id") or 0)
            fresh.update({
                "message_id": latest.get("id"),
                "text": latest.get("text", ""),
                "date": latest.get("date"),
            })
        return fresh

    def _context_hash(self, target: dict[str, Any], goal: str, work_fence: int) -> str:
        payload = json.dumps({"target": target, "goal": goal}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()

    async def _execute_action(
        self,
        *,
        action_class: WarmupActionClass,
        account_id: int,
        target: dict[str, Any],
        text: str | None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        account = get_account_by_id(account_id)
        if account is None:
            return {"error": "account_not_found"}
        session_id = account["session_id"]
        username = target.get("username")
        if (account.get("provider") or "").lower() == "ks_go":
            mapping = {
                WarmupActionClass.BG_READ: "read_messages",
                WarmupActionClass.BG_READ_MARK: "read_messages",
                WarmupActionClass.BG_JOIN: "join_channel",
                WarmupActionClass.BG_LEAVE: "leave_channel",
                WarmupActionClass.BG_REACTION: "send_reaction",
                WarmupActionClass.BG_POST_COMMENT: "send_comment",
                WarmupActionClass.BG_FREE_CHAT: "send_message",
                WarmupActionClass.BG_DIALOG_TURN: "dialog_turn",
            }
            mapped = mapping.get(action_class)
            if mapped is None:
                return {"error": "unsupported_action_class", "error_type": "UNSUPPORTED"}
            return await ks_go_executor.execute(
                mapped,
                account_id=int(session_id),
                username=username,
                target=target,
                text=text,
            )
        if action_class == WarmupActionClass.BG_READ:
            if not username:
                return {"error": "target_username_required"}
            return await self.read_executor._read_messages(
                session_id,
                {"channel_username": username, "duration_seconds": 0},
            )
        if action_class == WarmupActionClass.BG_READ_MARK:
            peer = await self.telegram.resolve_peer(session_id, username)
            return await self.telegram.mark_history_read(session_id, peer, max_id=int(target["message_id"]))
        if action_class == WarmupActionClass.BG_JOIN:
            return await self.telegram.join_chat(session_id, username, request_id=request_id)
        if action_class == WarmupActionClass.BG_LEAVE:
            peer = await self.telegram.resolve_peer(session_id, username)
            return await self.telegram.leave_chat(session_id, peer, request_id=request_id)
        if action_class == WarmupActionClass.BG_REACTION:
            return await self.telegram.send_reaction(session_id, username, int(target["message_id"]), target.get("emoji", "👍"), request_id=request_id)
        if action_class in {WarmupActionClass.BG_POST_COMMENT, WarmupActionClass.BG_FREE_CHAT, WarmupActionClass.BG_DIALOG_TURN}:
            peer = await self.telegram.resolve_peer(session_id, username)
            return await self.telegram.send_reply(
                session_id,
                peer,
                text or "",
                reply_to_msg_id=target.get("message_id") if action_class == WarmupActionClass.BG_POST_COMMENT else target.get("incoming_message_id"),
                request_id=request_id,
            )
        if action_class == WarmupActionClass.BG_VOTE:
            peer = await self.telegram.resolve_peer(session_id, username)
            return await self.telegram.vote_poll(session_id, peer, int(target["message_id"]), target.get("option", "0"), request_id=request_id)
        if action_class == WarmupActionClass.BG_BOT_BUTTON:
            peer = await self.telegram.resolve_peer(session_id, username)
            return await self.telegram.press_bot_button(session_id, peer, int(target["message_id"]), target["button_data"], request_id=request_id)
        return {"error": "unsupported_action_class"}

    async def _apply_ks_go_incoming(self, *, account: dict[str, Any], targets, now: datetime) -> None:
        account_id = account["id"]
        for target in targets:
            username = target.username
            if not username:
                continue
            subscription_id = f"poll:{account_id}:{target.peer_id}"
            await self.subscriptions.ensure(
                account_id=account_id,
                peer_id=target.peer_id,
                subscription_id=subscription_id,
            )
            try:
                async with KsGoClient() as client:
                    messages = await client.get_chat_history(
                        int(account["session_id"]), username, limit=10
                    )
            except KsGoError as exc:
                logger.warning("ks_go history failed for %s: %s", username, exc)
                continue
            for message in messages:
                message_id = message.get("id")
                if not message_id:
                    continue
                await ApplyWarmupIncomingMessageUseCase(
                    programs=self.programs,
                    signals=WarmupSignalRepository(),
                    plan=PlanWarmupEpisodeUseCase(
                        programs=self.programs,
                        episodes=self.episodes,
                        planner=self._planner_client(),
                        experiment=self._experiment,
                    ),
                    conversations=self.conversations,
                ).execute(
                    account_id=account_id,
                    peer_id=target.peer_id,
                    message_id=int(message_id),
                    subscription_id=subscription_id,
                    received_at=now,
                    payload={
                        "peer_type": target.peer_type,
                        "username": username,
                        "target_id": target.id,
                        "membership": target.membership,
                        "discussion_allowed": target.discussion_allowed,
                        "language": target.language,
                        "text": str(message.get("text") or message.get("message") or "")[:280],
                        "sender_id": message.get("sender_id"),
                        "date": message.get("date"),
                        "reply_to_msg_id": message.get("reply_to_msg_id"),
                        "thread_root_id": message.get("thread_root_id"),
                        "mentioned": message.get("mentioned", False),
                        "correct_own_answer": message.get("correct_own_answer", False),
                    },
                )

    async def _poll_ks_go_subscriptions(self, *, account: dict[str, Any], now: datetime) -> None:
        """Bounded catch-up over KS GO dialogs; no raw RPC and no blind retries."""
        targets = await self.targets.list_eligible(account_id=account["id"])
        if not targets:
            return
        await self._apply_ks_go_incoming(account=account, targets=targets, now=now)

    async def _poll_subscriptions(self, *, account_id: int, now: datetime) -> None:
        account = get_account_by_id(account_id)
        if account is None:
            return
        if (account.get("provider") or "").lower() == "ks_go":
            await self._poll_ks_go_subscriptions(account=account, now=now)
            return
        for target in await self.targets.list_eligible(account_id=account_id):
            username = target.username
            if not username:
                continue
            subscription_id = f"poll:{account_id}:{target.peer_id}"
            await self.subscriptions.ensure(
                account_id=account_id,
                peer_id=target.peer_id,
                subscription_id=subscription_id,
            )
            peer = await self.telegram.resolve_peer(account["session_id"], username)
            history = await self.telegram.get_chat_history(account["session_id"], peer, limit=20)
            if history.get("error"):
                continue
            messages = self.read_executor._parse_chat_messages(history.get("result", history))
            for message in messages:
                message_id = message.get("id")
                if not message_id:
                    continue
                await ApplyWarmupIncomingMessageUseCase(
                    programs=self.programs,
                    signals=__import__("warmup_sqlite").WarmupSignalRepository(),
                    plan=PlanWarmupEpisodeUseCase(
                        programs=self.programs,
                        episodes=self.episodes,
                        planner=self._planner_client(),
                        experiment=self._experiment,
                    ),
                    conversations=self.conversations,
                ).execute(
                    account_id=account_id,
                    peer_id=target.peer_id,
                    message_id=message_id,
                    subscription_id=subscription_id,
                    received_at=now,
                    payload={
                        "peer_type": target.peer_type,
                        "username": username,
                        "target_id": target.id,
                        "membership": "joined",
                        "discussion_allowed": target.discussion_allowed,
                        "language": target.language,
                        "topic_id": message.get("topic_id"),
                        "text": message.get("text", ""),
                        "sender_id": message.get("sender_id"),
                        "date": message.get("date"),
                        "reply_to_msg_id": message.get("reply_to_msg_id"),
                        "thread_root_id": message.get("thread_root_id"),
                        "mentioned": message.get("mentioned", False),
                        "correct_own_answer": message.get("correct_own_answer", False),
                    },
                )

    async def execute_work_action(self, *, account_id: int, work_fence: int, request_id: str, operation):
        """Run the actual order action through the same durable executor lane."""
        permit = await self.coordinator.admit_work(
            account_id=account_id,
            work_fence=work_fence,
            request_id=request_id,
        )
        try:
            result = await operation()
        except Exception:
            await self.coordinator.yield_permit(permit)
            raise
        await self.coordinator.complete_permit(permit)
        await self.coordinator.yield_work_pending(account_id=account_id, request_id=request_id)
        return result

    async def attach_work(
        self,
        *,
        account_id: int,
        work_id: int,
        work_type: WorkType = WorkType.ORDER,
        work_mode: WorkMode = WorkMode.EXCLUSIVE,
        now: datetime | None = None,
    ):
        """Pre-order reservation path with readiness and actual drain before commit."""
        return await WarmupWorkAssignmentService(
            programs=self.programs,
            domain=self.domain,
            handoffs=self.handoffs,
            work_assignments=self.work_assignments,
            outbox=self.outbox,
            legacy_permission=settings.warmup_legacy_permission,
            actions=self.actions,
            episodes=self.episodes,
        ).attach(
            account_id=account_id,
            work_id=work_id,
            work_type=work_type,
            work_mode=work_mode,
            required=True,
            now=now,
        )

    async def detach_work(self, *, account_id: int, now: datetime | None = None):
        return await DetachWarmupWorkUseCase(
            programs=self.programs,
            domain=self.domain,
            outbox=self.outbox,
            work_assignments=self.work_assignments,
        ).execute(account_id=account_id, now=now)

    async def reconcile_unknown_with_evidence(
        self,
        *,
        request_id: str,
        task_uuid: str,
        success: bool,
        result: dict[str, Any] | None = None,
        task_error: dict[str, Any] | None = None,
    ):
        """Reconcile only operator/evidence-backed UNKNOWN, never a blind retry."""
        return await ReconcileWarmupUnknownActionUseCase(actions=self.actions, programs=self.programs).execute(
            request_id=request_id,
            ks_go_task_uuid=task_uuid,
            outcome=WarmupActionOutcome.RECONCILED_SUCCESS if success else WarmupActionOutcome.RECONCILED_FAILED,
            result=result,
            task_error=task_error,
            completed_at=datetime.now(UTC),
        )

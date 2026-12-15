"""Shared, transport-independent contracts for the permanent warmup domain."""

from __future__ import annotations

import json
from datetime import datetime
from enum import StrEnum
from typing import Any

import pydantic

from ks_core.schema.base import BaseModel


class WarmupProgramState(StrEnum):
    LEGACY_REVIEW = "legacy_review"
    BASELINE = "baseline"
    WARMING = "warming"
    READY = "ready"
    ATTACHING = "attaching"
    ATTACHED = "attached"
    INCIDENT_HOLD = "incident_hold"
    CLOSED = "closed"


class WarmupPreviousState(StrEnum):
    WARMING = "warming"
    READY = "ready"
    ATTACHED = "attached"


class WorkMode(StrEnum):
    NO_WORK = "no_work"
    EXCLUSIVE = "exclusive"
    PASSIVE_SHARED = "passive_shared"


class WorkType(StrEnum):
    NO_WORK_TYPE = "no_work_type"
    ORDER = "order"
    FUTURE_WORK = "future_work"


class ReadinessDecisionKind(StrEnum):
    NO_DECISION = "no_decision"
    ELIGIBLE = "eligible"
    EXPIRED = "expired"


class WarmupHealth(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"


class WarmupCloseCause(StrEnum):
    NO_CLOSE = "no_close"
    TERMINAL = "terminal"
    DELETED = "deleted"
    ADMIN = "admin"


class WarmupActionClass(StrEnum):
    WORK = "work"
    BG_READ = "bg_read"
    BG_REACTION = "bg_reaction"
    BG_POST_COMMENT = "bg_post_comment"
    BG_BOT_BUTTON = "bg_bot_button"
    BG_FREE_CHAT = "bg_free_chat"
    BG_PRIVATE = "bg_private"
    BG_DIALOG_TURN = "bg_dialog_turn"
    BG_JOIN = "bg_join"
    BG_LEAVE = "bg_leave"
    BG_READ_MARK = "bg_read_mark"
    BG_VOTE = "bg_vote"


class WarmupActionOrigin(StrEnum):
    WORK = "work"
    WARMUP = "warmup"
    WARMUP_SHARED = "warmup_shared"
    PRIVATE_REPLY = "private_reply"
    MANUAL = "manual"
    SYSTEM = "system"
    UNKNOWN = "unknown"


class WarmupActionOutcome(StrEnum):
    NO_OUTCOME = "no_outcome"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"
    RECONCILED_SUCCESS = "reconciled_success"
    RECONCILED_FAILED = "reconciled_failed"
    YIELDED = "yielded"


class ScenarioMode(StrEnum):
    OBSERVE = "observe"
    PASSIVE = "passive"
    COMMUNITY = "community"
    MAINTENANCE = "maintenance"
    PASSIVE_SHARED = "passive_shared"
    EXCLUSIVE = "exclusive"


class ModelRole(StrEnum):
    PLANNER = "planner"
    WRITER = "writer"


class ReadinessDecision(BaseModel):
    model_config = pydantic.ConfigDict(use_enum_values=False)

    decision_id: int = pydantic.Field(gt=0)
    kind: ReadinessDecisionKind
    program_revision: int = pydantic.Field(ge=0)
    evidence_revision: int = pydantic.Field(ge=0)
    evaluated_at: datetime
    valid_until: datetime
    blockers: tuple[str, ...] = ()


class WarmupProgram(BaseModel):
    model_config = pydantic.ConfigDict(validate_assignment=True, use_enum_values=False)

    account_id: int = pydantic.Field(gt=0)
    state: WarmupProgramState = WarmupProgramState.WARMING
    state_before_attach: WarmupPreviousState = WarmupPreviousState.WARMING
    state_before_incident: WarmupPreviousState = WarmupPreviousState.WARMING
    work_mode: WorkMode = WorkMode.NO_WORK
    work_type: WorkType = WorkType.NO_WORK_TYPE
    work_id: int | None = None
    last_work_type: WorkType = WorkType.NO_WORK_TYPE
    work_paused: bool = False
    future_shared_allowed: bool = False
    behavior_id: str
    original_behavior_id: str
    decision: ReadinessDecision | None = None
    state_version: int = pydantic.Field(ge=0, default=0)
    program_revision: int = pydantic.Field(ge=0, default=1)
    evidence_revision: int = pydantic.Field(ge=0, default=1)
    work_revision: int = pydantic.Field(ge=0, default=0)
    work_fence: int = pydantic.Field(ge=0, default=0)
    health: WarmupHealth = WarmupHealth.HEALTHY
    manual_hold: bool = False
    incompatible_open: bool = False
    unknown_open: bool = False
    evidence_fresh: bool = True
    close_cause: WarmupCloseCause = WarmupCloseCause.NO_CLOSE
    detach_count: int = pydantic.Field(ge=0, default=0)
    attach_rejected: int = pydantic.Field(ge=0, default=0)


class WarmupEpisodeState(StrEnum):
    PROPOSED = "proposed"
    SCHEDULED = "scheduled"
    ADMITTED = "admitted"
    RUNNING = "running"
    COMPLETED = "completed"
    NOOP = "noop"
    ABORTED = "aborted"
    FAILED = "failed"
    EXPIRED = "expired"
    YIELDED = "yielded"


class WarmupActionState(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    RESERVED = "reserved"
    SUBMITTED = "submitted"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class WarmupEpisode(BaseModel):
    model_config = pydantic.ConfigDict(use_enum_values=False)

    id: int | None = None
    episode_uuid: str
    account_id: int = pydantic.Field(gt=0)
    program_revision: int = pydantic.Field(ge=0)
    work_fence: int = pydantic.Field(ge=0)
    work_id: int | None = None
    origin: WarmupActionOrigin
    coexistence_policy: WorkMode
    policy_version: int = pydantic.Field(ge=1)
    behavior_profile_version: int = pydantic.Field(ge=1)
    target: dict[str, Any] = pydantic.Field(default_factory=dict)
    planned_start: datetime
    planned_end: datetime
    goal: str
    state: WarmupEpisodeState
    reason: str | None = None
    created_at: datetime
    updated_at: datetime


class WarmupAction(BaseModel):
    model_config = pydantic.ConfigDict(use_enum_values=False)

    action_uuid: str
    episode_id: int = pydantic.Field(gt=0)
    account_id: int = pydantic.Field(gt=0)
    request_id: str = pydantic.Field(min_length=1)
    origin: WarmupActionOrigin
    action_class: WarmupActionClass
    state: WarmupActionState
    outcome: WarmupActionOutcome
    semantic_dedup_key: str = pydantic.Field(min_length=1)
    target: dict[str, Any]
    payload: dict[str, Any]
    context_hash: str = pydantic.Field(min_length=1)
    not_before: datetime
    deadline: datetime
    ks_go_task_uuid: str | None = None
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    result: dict[str, Any] | None = None
    task_error: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class WarmupTarget(BaseModel):
    id: int | None = None
    account_id: int = pydantic.Field(gt=0)
    peer_id: int
    peer_type: str
    username: str | None = None
    status: str
    language: str | None = None
    topics: list[str] = pydantic.Field(default_factory=list)
    discussion_allowed: bool = False
    linked_chat_id: int | None = None
    membership: str
    created_at: datetime
    updated_at: datetime


class KnowledgeItem(BaseModel):
    id: int | None = None
    version: int = pydantic.Field(ge=1)
    topic: str
    locale: str
    content: str
    applicability: str
    source_ref: str
    review_state: str
    risk_level: str
    valid_from: datetime
    valid_until: datetime
    created_at: datetime


class WarmupConversation(BaseModel):
    id: int | None = None
    account_id: int = pydantic.Field(gt=0)
    peer_id: int
    topic_id: int | None = None
    root_message_id: int
    thread_epoch: int = pydantic.Field(ge=1)
    state: str
    context: dict[str, Any]
    last_incoming_id: int | None = None
    last_outgoing_id: int | None = None
    turn_count: int = pydantic.Field(ge=0)
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class WarmupExperimentArm(StrEnum):
    CONTROL = "control"
    PASSIVE = "passive"
    COMMUNITY = "community"
    SHARED_EXPERIMENT = "shared_experiment"


class WarmupExperimentAssignment(BaseModel):
    id: int | None = None
    account_id: int = pydantic.Field(gt=0)
    experiment_id: str
    arm: WarmupExperimentArm
    strata: dict[str, Any]
    assigned_at: datetime


class WarmupTargetObservation(BaseModel):
    id: int | None = None
    account_id: int = pydantic.Field(gt=0)
    target_id: int = pydantic.Field(gt=0)
    context: dict[str, Any]
    observed_at: datetime
    created_at: datetime


class WorkAssignment(BaseModel):
    model_config = pydantic.ConfigDict(use_enum_values=False)

    work_id: int = pydantic.Field(gt=0)
    account_id: int = pydantic.Field(gt=0)
    work_type: WorkType
    mode: WorkMode
    priority: int = pydantic.Field(default=100, ge=1, le=1000)
    revision: int = pydantic.Field(ge=1, default=1)
    work_fence: int = pydantic.Field(ge=1)
    active: bool = True
    detached_at: datetime | None = None


class WarmupHandoffState(StrEnum):
    ATTACHING = "attaching"
    DRAINING = "draining"
    COMPLETED = "completed"
    ABORTED = "aborted"


class WarmupHandoff(BaseModel):
    model_config = pydantic.ConfigDict(use_enum_values=False)

    handoff_uuid: str
    account_id: int = pydantic.Field(gt=0)
    work_id: int = pydantic.Field(gt=0)
    state: WarmupHandoffState
    decision_id: int = pydantic.Field(gt=0)
    work_mode: WorkMode
    work_type: WorkType
    work_revision: int = pydantic.Field(ge=0)
    work_fence: int = pydantic.Field(ge=0)
    state_before_attach: WarmupPreviousState
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class BehaviorInstance(BaseModel):
    behavior_id: str
    family: str
    active_window_start_minute: int = pydantic.Field(ge=0, le=1439)
    active_window_end_minute: int = pydantic.Field(ge=1, le=1440)
    session_length_minutes: int = pydantic.Field(gt=0)
    join_propensity: float = pydantic.Field(ge=0, le=1)
    reaction_propensity: float = pydantic.Field(ge=0, le=1)
    question_propensity: float = pydantic.Field(ge=0, le=1)
    answer_propensity: float = pydantic.Field(ge=0, le=1)
    noop_propensity: float = pydantic.Field(ge=0, le=1)
    new_target_propensity: float = pydantic.Field(ge=0, le=1)
    continuation_propensity: float = pydantic.Field(ge=0, le=1)
    max_actions_per_episode: int = pydantic.Field(gt=0)
    max_thread_turns: int = pydantic.Field(gt=0)
    languages: tuple[str, ...]
    primary_interests: tuple[str, ...]
    secondary_interests: tuple[str, ...]
    planner_style: str
    writer_style: str
    next_plan_epoch: int = pydantic.Field(ge=0, default=0)

    def normalized_vector(self) -> str:
        payload = self.model_dump(mode="json", exclude={"next_plan_epoch"})
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class BehaviorPlan(BaseModel):
    behavior_id: str
    plan_epoch: int = pydantic.Field(gt=0)
    not_before: datetime
    goal: str


class ModelProfile(BaseModel):
    model_config = pydantic.ConfigDict(use_enum_values=False)

    profile_id: str = pydantic.Field(min_length=1)
    role: ModelRole
    provider: str = pydantic.Field(min_length=1)
    model: str = pydantic.Field(min_length=1)
    options: dict[str, Any] = pydantic.Field(default_factory=dict)
    prompt_version: str = pydantic.Field(min_length=1)
    schema_version: str = pydantic.Field(min_length=1)
    timeout_seconds: int = pydantic.Field(gt=0)
    fallback_profile_id: str | None = None


class ModelAssignment(BaseModel):
    planner: ModelProfile
    writer: ModelProfile

    @pydantic.model_validator(mode="after")
    def validate_roles(self) -> ModelAssignment:
        if self.planner.role != ModelRole.PLANNER:
            raise ValueError("planner profile must have role=planner")
        if self.writer.role != ModelRole.WRITER:
            raise ValueError("writer profile must have role=writer")
        return self

    def with_planner(self, profile: ModelProfile) -> ModelAssignment:
        return ModelAssignment(planner=profile, writer=self.writer)

    def with_writer(self, profile: ModelProfile) -> ModelAssignment:
        return ModelAssignment(planner=self.planner, writer=profile)

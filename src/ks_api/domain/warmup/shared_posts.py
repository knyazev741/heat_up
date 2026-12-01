"""Per-post one-shot shared comment policy and evidence history."""

from __future__ import annotations

from dataclasses import dataclass, replace

from ks_api.domain.warmup.errors import WarmupCapabilityError, WarmupTransitionError
from ks_core.schema.warmup import ModelProfile, ModelRole
from ks_core.warmup.models import WritingRequest


@dataclass(frozen=True)
class SharedPostState:
    completed_post_ids: frozenset[int] = frozenset()
    sent_count: int = 0
    last_sent_request_id: int = 0
    last_sent_planner_profile: str = ""
    last_sent_writer_profile: str = ""
    last_sent_post_id: int = 0
    incoming_evidence_count: int = 0
    thread_epoch: int = 1
    last_detach_sent_count: int = 0


class SharedPostPolicy:
    def plan(self, state: SharedPostState, *, post_id: int, context_hash: str, style: str = "plain") -> WritingRequest:
        if post_id in state.completed_post_ids:
            raise WarmupCapabilityError("one_shot_complete", post_id=post_id)
        return WritingRequest(
            request_id=str(state.sent_count + 1),
            goal="comment_on_post",
            context_hash=context_hash,
            snapshot={"post_id": post_id},
            style=style,
        )

    def mark_sent(
        self,
        state: SharedPostState,
        *,
        post_id: int,
        request_id: int,
        planner_profile: ModelProfile,
        writer_profile: ModelProfile,
    ) -> SharedPostState:
        if post_id in state.completed_post_ids:
            raise WarmupCapabilityError("one_shot_complete", post_id=post_id)
        if planner_profile.role != ModelRole.PLANNER or writer_profile.role != ModelRole.WRITER:
            raise WarmupTransitionError("independent_writer_required", post_id=post_id)
        return SharedPostState(
            completed_post_ids=state.completed_post_ids | {post_id},
            sent_count=state.sent_count + 1,
            last_sent_request_id=request_id,
            last_sent_planner_profile=planner_profile.profile_id,
            last_sent_writer_profile=writer_profile.profile_id,
            last_sent_post_id=post_id,
            incoming_evidence_count=state.incoming_evidence_count,
            thread_epoch=state.thread_epoch,
            last_detach_sent_count=state.last_detach_sent_count,
        )

    def incoming(self, state: SharedPostState, *, post_id: int) -> SharedPostState:
        if post_id not in state.completed_post_ids:
            raise WarmupTransitionError("incoming_requires_completed_post", post_id=post_id)
        return replace(state, incoming_evidence_count=state.incoming_evidence_count + 1)

    def detach(self, state: SharedPostState) -> SharedPostState:
        return replace(state, thread_epoch=state.thread_epoch + 1, last_detach_sent_count=state.sent_count)

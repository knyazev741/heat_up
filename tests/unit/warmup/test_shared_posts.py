import pytest

from ks_api.domain.warmup.errors import WarmupCapabilityError
from ks_api.domain.warmup.shared_posts import SharedPostPolicy, SharedPostState
from ks_core.schema.warmup import ModelProfile, ModelRole


def profile(role: ModelRole) -> ModelProfile:
    return ModelProfile(
        profile_id=f"{role.value}-v1",
        role=role,
        provider="test",
        model="test-model",
        options={},
        prompt_version="v1",
        schema_version="v1",
        timeout_seconds=10,
    )


def test_one_shot_is_per_post_and_new_independent_post_is_allowed() -> None:
    policy = SharedPostPolicy()
    state = SharedPostState()
    policy.plan(state, post_id=1, context_hash="h1")
    sent = policy.mark_sent(
        state,
        post_id=1,
        request_id=1,
        planner_profile=profile(ModelRole.PLANNER),
        writer_profile=profile(ModelRole.WRITER),
    )

    with pytest.raises(WarmupCapabilityError) as exc:
        policy.plan(sent, post_id=1, context_hash="h1")
    assert exc.value.reason_code == "one_shot_complete"

    policy.plan(sent, post_id=2, context_hash="h2")
    incoming = policy.incoming(sent, post_id=1)
    assert incoming.incoming_evidence_count == 1

    detached = policy.detach(incoming)
    assert detached.thread_epoch == 2
    assert detached.last_detach_sent_count == 1

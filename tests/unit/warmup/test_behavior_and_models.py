from itertools import count

import pytest

from ks_api.domain.warmup.behavior import BehaviorInstanceGenerator
from ks_core.schema.warmup import ModelAssignment, ModelProfile, ModelRole


def test_cohort_has_one_hundred_distinct_persisted_behavior_vectors() -> None:
    seeds = count(1000)
    ids = count(1)
    generator = BehaviorInstanceGenerator(
        seed_factory=lambda: next(seeds),
        id_factory=lambda: f"behavior-{next(ids)}",
    )

    cohort = generator.generate_cohort(100)

    assert len(cohort) == 100
    assert len({item.behavior_id for item in cohort}) == 100
    assert len({item.normalized_vector() for item in cohort}) == 100
    assert all(not hasattr(item, "account_id") for item in cohort)


def test_replan_changes_only_the_selected_behavior_instance() -> None:
    seeds = count(2000)
    ids = count(1)
    generator = BehaviorInstanceGenerator(
        seed_factory=lambda: next(seeds),
        id_factory=lambda: f"behavior-{next(ids)}",
    )
    first, second = generator.generate_cohort(2)

    plan = generator.replan(first, plan_epoch=3)

    assert plan.behavior_id == first.behavior_id
    assert plan.plan_epoch == 3
    assert second.next_plan_epoch == 0
    assert first.next_plan_epoch == 0


def model(role: ModelRole, timeout: int, fallback: str | None = None) -> ModelProfile:
    return ModelProfile(
        profile_id=f"{role.value}-v1",
        role=role,
        provider="test-provider",
        model="test-model",
        options={"temperature": 0.4 if role == ModelRole.PLANNER else 0.9},
        prompt_version=f"{role.value}-prompt-v1",
        schema_version=f"{role.value}-schema-v1",
        timeout_seconds=timeout,
        fallback_profile_id=fallback,
    )


def test_planner_and_writer_assignments_are_independent() -> None:
    planner = model(ModelRole.PLANNER, timeout=12)
    writer = model(ModelRole.WRITER, timeout=7, fallback="writer-fallback-v1")
    assignment = ModelAssignment(planner=planner, writer=writer)

    changed = assignment.with_writer(model(ModelRole.WRITER, timeout=3))

    assert changed.planner == planner
    assert changed.writer.timeout_seconds == 3
    assert changed.writer.prompt_version != changed.planner.prompt_version
    assert changed.writer.fallback_profile_id is None


def test_model_assignment_rejects_cross_role_substitution() -> None:
    with pytest.raises(ValueError, match="role=planner"):
        ModelAssignment(
            planner=model(ModelRole.WRITER, timeout=5),
            writer=model(ModelRole.PLANNER, timeout=5),
        )

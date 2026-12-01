from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from ks_api.domain.warmup.errors import WarmupDuplicateError
from ks_api.domain.warmup.experiments import WarmupExperimentPolicy
from ks_core.schema.warmup import WarmupExperimentArm


@pytest.mark.asyncio
async def test_control_arm_is_persisted_and_blocks_public_activity() -> None:
    experiments = AsyncMock()
    policy = WarmupExperimentPolicy(experiments=experiments)

    arm = await policy.arm_for(account_id=42, behavior_id="behavior-secret")

    assert isinstance(arm, WarmupExperimentArm)
    experiments.get_or_assign.assert_awaited_once()
    assert not WarmupExperimentPolicy.permits(WarmupExperimentArm.CONTROL, shared=False, public=True)


def test_shared_requires_experimental_arm() -> None:
    assert WarmupExperimentPolicy.permits(WarmupExperimentArm.SHARED_EXPERIMENT, shared=True, public=True)
    assert not WarmupExperimentPolicy.permits(WarmupExperimentArm.COMMUNITY, shared=True, public=True)
    assert WarmupExperimentPolicy.permits(WarmupExperimentArm.COMMUNITY, shared=False, public=True)


@pytest.mark.asyncio
async def test_assignment_is_deterministic_and_does_not_use_account_id_as_seed() -> None:
    experiments = AsyncMock()
    policy = WarmupExperimentPolicy(experiments=experiments)

    first = await policy.arm_for(account_id=1, behavior_id="same-secret")
    second = await policy.arm_for(account_id=999999, behavior_id="same-secret")

    assert first == second


@pytest.mark.asyncio
async def test_repository_rejects_conflicting_assignment(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import database
    from warmup_sqlite import WarmupExperimentRepository

    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    repository = WarmupExperimentRepository()
    await repository.get_or_assign(
        account_id=42,
        experiment_id="warmup_effectiveness_v1",
        arm=WarmupExperimentArm.CONTROL,
        strata={"bucket": 5},
        assigned_at=datetime.now(UTC),
    )

    with pytest.raises(WarmupDuplicateError):
        await repository.get_or_assign(
            account_id=42,
            experiment_id="warmup_effectiveness_v1",
            arm=WarmupExperimentArm.COMMUNITY,
            strata={"bucket": 50},
            assigned_at=datetime.now(UTC),
        )

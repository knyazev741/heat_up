from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import pytest

from ks_api.application.warmup.episodes import PlanWarmupEpisodeUseCase
from ks_core.schema.warmup import WarmupEpisodeState, WarmupExperimentArm, WarmupProgramState, WorkMode, WorkType

from .helpers import NOW, make_program


@pytest.fixture(autouse=True)
def no_transaction(monkeypatch):
    @asynccontextmanager
    async def noop():
        yield

    monkeypatch.setattr("ks_api.application.warmup.episodes.unit_of_work", noop)


class Programs:
    def __init__(self, program) -> None:
        self.program = program

    async def get_or_raise(self, account_id: int):
        return self.program


class Episodes:
    def __init__(self) -> None:
        self.created = None

    async def create(self, episode):
        self.created = episode
        return episode


class Experiment:
    def __init__(self, arm: WarmupExperimentArm) -> None:
        self.arm = arm

    async def arm_for(self, *, account_id: int, behavior_id: str):
        return self.arm


@pytest.mark.asyncio
async def test_control_arm_creates_noop_instead_of_warmup() -> None:
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(
        programs=Programs(make_program()),
        episodes=episodes,
        experiment=Experiment(WarmupExperimentArm.CONTROL),
    )

    episode = await use_case.execute(
        account_id=42,
        goal="comment_on_post",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
    )

    assert episode.state == WarmupEpisodeState.NOOP
    assert episode.reason == "experiment_control"
    assert episodes.created is None


@pytest.mark.asyncio
async def test_passive_arm_blocks_public_comment() -> None:
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(
        programs=Programs(make_program()),
        episodes=episodes,
        experiment=Experiment(WarmupExperimentArm.PASSIVE),
    )

    episode = await use_case.execute(
        account_id=42,
        goal="comment_on_post",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
    )

    assert episode.state == WarmupEpisodeState.NOOP
    assert episode.reason == "experiment_arm_blocked"


@pytest.mark.asyncio
async def test_community_arm_allows_reading() -> None:
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(
        programs=Programs(make_program()),
        episodes=episodes,
        experiment=Experiment(WarmupExperimentArm.COMMUNITY),
    )

    episode = await use_case.execute(
        account_id=42,
        goal="read_updates",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
    )

    assert episode.goal == "read_updates"
    assert episodes.created is not None


@pytest.mark.asyncio
async def test_shared_experiment_is_required_for_shared_comment() -> None:
    program = make_program(
        state=WarmupProgramState.ATTACHED,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_type=WorkType.ORDER,
        decision=None,
    )
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(
        programs=Programs(program),
        episodes=episodes,
        experiment=Experiment(WarmupExperimentArm.SHARED_EXPERIMENT),
    )

    episode = await use_case.execute(
        account_id=42,
        goal="comment_on_post",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
    )

    assert episode.state == WarmupEpisodeState.SCHEDULED


@pytest.mark.asyncio
async def test_shared_mode_is_not_allowed_in_community_arm() -> None:
    program = make_program(
        state=WarmupProgramState.ATTACHED,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_type=WorkType.ORDER,
        decision=None,
    )
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(
        programs=Programs(program),
        episodes=episodes,
        experiment=Experiment(WarmupExperimentArm.COMMUNITY),
    )

    episode = await use_case.execute(
        account_id=42,
        goal="comment_on_post",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
    )

    assert episode.state == WarmupEpisodeState.NOOP
    assert episode.reason == "experiment_shared_not_allowed"

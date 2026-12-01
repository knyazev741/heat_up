from contextlib import asynccontextmanager
from datetime import timedelta

import pytest

from ks_api.application.warmup.episodes import PlanWarmupEpisodeUseCase
from ks_api.application.warmup.errors import WarmupUseCaseError

from .helpers import NOW, make_program


@pytest.fixture(autouse=True)
def no_transaction(monkeypatch):
    @asynccontextmanager
    async def noop():
        yield

    monkeypatch.setattr("ks_api.application.warmup.episodes.unit_of_work", noop)


class Planner:
    def __init__(self, result: str | None) -> None:
        self.result = result
        self.calls = []

    async def choose_goal(self, *, snapshot, allowed_goals):
        self.calls.append((snapshot, allowed_goals))
        return self.result


class Programs:
    async def get_or_raise(self, account_id: int):
        return make_program()


class Episodes:
    def __init__(self) -> None:
        self.created = None

    async def create(self, episode):
        self.created = episode
        return episode


@pytest.mark.asyncio
async def test_auto_goal_uses_planner_with_snapshot_and_whitelist() -> None:
    planner = Planner("read_updates")
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(programs=Programs(), episodes=episodes, planner=planner)

    episode = await use_case.execute(
        account_id=42,
        goal="auto",
        planned_start=NOW,
        planned_end=NOW + timedelta(minutes=5),
        expected_work_fence=0,
        target={"post_id": 777},
    )

    assert episode.goal == "read_updates"
    assert planner.calls[0][0] == {"post_id": 777}
    assert "rest" in planner.calls[0][1]


@pytest.mark.asyncio
async def test_auto_goal_abstain_does_not_create_episode() -> None:
    episodes = Episodes()
    use_case = PlanWarmupEpisodeUseCase(programs=Programs(), episodes=episodes, planner=Planner(None))

    with pytest.raises(WarmupUseCaseError) as exc:
        await use_case.execute(
            account_id=42,
            goal="auto",
            planned_start=NOW,
            planned_end=NOW + timedelta(minutes=5),
            expected_work_fence=0,
        )

    assert exc.value.reason_code == "planner_abstain"
    assert episodes.created is None


@pytest.mark.asyncio
async def test_auto_goal_without_planner_fails_closed() -> None:
    use_case = PlanWarmupEpisodeUseCase(programs=Programs(), episodes=Episodes(), planner=None)

    with pytest.raises(WarmupUseCaseError) as exc:
        await use_case.execute(
            account_id=42,
            goal="auto",
            planned_start=NOW,
            planned_end=NOW + timedelta(minutes=5),
            expected_work_fence=0,
        )

    assert exc.value.reason_code == "planner_unavailable"

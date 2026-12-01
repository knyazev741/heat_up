from datetime import UTC, datetime

import pytest

from ks_api.application.warmup.episodes import ListDueWarmupEpisodesQuery
from ks_api.application.warmup.noop import MarkWarmupEpisodeNoopUseCase
from ks_core.schema.warmup import WarmupEpisodeState


class FakeEpisodes:
    def __init__(self) -> None:
        self.calls = []

    async def mark_noop(self, episode_uuid: str, *, reason: str):
        self.calls.append(("noop", episode_uuid, reason))
        return type("Episode", (), {"state": WarmupEpisodeState.NOOP, "reason": reason})()

    async def expire_stale(self, *, now: datetime) -> int:
        self.calls.append(("expire", now))
        return 1

    async def recover_running(self, *, now: datetime) -> int:
        self.calls.append(("recover", now))
        return 1

    async def list_due(self, *, now: datetime, limit: int):
        self.calls.append(("list", now, limit))
        return []


@pytest.mark.asyncio
async def test_writer_abstain_marks_episode_noop() -> None:
    episodes = FakeEpisodes()
    result = await MarkWarmupEpisodeNoopUseCase(episodes=episodes).execute(
        episode_uuid="episode-1",
        reason="writer_abstain",
    )

    assert result.state == WarmupEpisodeState.NOOP
    assert episodes.calls == [("noop", "episode-1", "writer_abstain")]


@pytest.mark.asyncio
async def test_due_query_expires_and_recovers_before_listing() -> None:
    episodes = FakeEpisodes()
    now = datetime.now(UTC)

    await ListDueWarmupEpisodesQuery(episodes=episodes).execute(now=now, limit=10)

    assert [call[0] for call in episodes.calls] == ["expire", "recover", "list"]

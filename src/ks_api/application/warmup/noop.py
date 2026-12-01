"""Explicit NOOP transition for skipped context-dependent episodes."""

from __future__ import annotations

from warmup_sqlite import WarmupEpisodeRepository
from ks_core.schema.warmup import WarmupEpisode


class MarkWarmupEpisodeNoopUseCase:
    def __init__(self, *, episodes: WarmupEpisodeRepository) -> None:
        self._episodes = episodes

    async def execute(self, *, episode_uuid: str, reason: str) -> WarmupEpisode:
        return await self._episodes.mark_noop(episode_uuid, reason=reason)

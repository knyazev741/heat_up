"""Record observations after target reads."""

from __future__ import annotations

from datetime import datetime

from warmup_sqlite import WarmupTargetObservationRepository
from ks_core.schema.warmup import WarmupTargetObservation


class RecordWarmupTargetObservationUseCase:
    def __init__(self, *, observations: WarmupTargetObservationRepository) -> None:
        self._observations = observations

    async def execute(
        self, *, account_id: int, target_id: int, context: dict, observed_at: datetime
    ) -> WarmupTargetObservation:
        return await self._observations.create(
            account_id=account_id, target_id=target_id, context=context, observed_at=observed_at
        )

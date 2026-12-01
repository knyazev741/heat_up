"""Deterministic, persisted experiment arm assignment for effectiveness evaluation."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from warmup_sqlite import WarmupExperimentRepository
from ks_core.schema.warmup import WarmupExperimentArm


class WarmupExperimentPolicy:
    def __init__(
        self, *, experiments: WarmupExperimentRepository, experiment_id: str = "warmup_effectiveness_v1"
    ) -> None:
        self._experiments = experiments
        self._experiment_id = experiment_id

    async def arm_for(self, *, account_id: int, behavior_id: str) -> WarmupExperimentArm:
        digest = hashlib.sha256(f"{self._experiment_id}:{behavior_id}".encode()).digest()
        bucket = int.from_bytes(digest[:4], "big") % 100
        if bucket < 10:
            arm = WarmupExperimentArm.CONTROL
        elif bucket < 45:
            arm = WarmupExperimentArm.PASSIVE
        elif bucket < 85:
            arm = WarmupExperimentArm.COMMUNITY
        else:
            arm = WarmupExperimentArm.SHARED_EXPERIMENT
        await self._experiments.get_or_assign(
            account_id=account_id,
            experiment_id=self._experiment_id,
            arm=arm,
            strata={"bucket": bucket},
            assigned_at=datetime.now(UTC),
        )
        return arm

    @staticmethod
    def permits(arm: WarmupExperimentArm, *, shared: bool, public: bool) -> bool:
        if arm == WarmupExperimentArm.CONTROL:
            return False
        if shared:
            return arm == WarmupExperimentArm.SHARED_EXPERIMENT
        if public:
            return arm in {WarmupExperimentArm.COMMUNITY, WarmupExperimentArm.SHARED_EXPERIMENT}
        return True

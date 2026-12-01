"""Durable observations collected while reading Targets."""

from __future__ import annotations

from datetime import datetime

from ks_api.database.model.warmup import WarmupTargetObservationModel
from ks_api.database.mysql import mysql
from ks_core.schema.warmup import WarmupTargetObservation


class WarmupTargetObservationRepository:
    async def create(
        self, *, account_id: int, target_id: int, context: dict, observed_at: datetime
    ) -> WarmupTargetObservation:
        created = await mysql.create(
            WarmupTargetObservationModel,
            account_id=account_id,
            target_id=target_id,
            context=context,
            observed_at=observed_at,
        )
        return WarmupTargetObservation(
            id=created.id,
            account_id=account_id,
            target_id=target_id,
            context=context,
            observed_at=observed_at,
            created_at=created.created_at,
        )

    async def list_for_target(
        self, *, account_id: int, target_id: int, limit: int = 20
    ) -> list[WarmupTargetObservation]:
        query = (
            WarmupTargetObservationModel.select()
            .where(
                (WarmupTargetObservationModel.account_id == account_id)
                & (WarmupTargetObservationModel.target_id == target_id)
            )
            .order_by(WarmupTargetObservationModel.observed_at.desc())
            .limit(limit)
        )
        return [
            WarmupTargetObservation(
                id=model.id,
                account_id=model.account_id,
                target_id=model.target_id,
                context=model.context,
                observed_at=model.observed_at,
                created_at=model.created_at,
            )
            for model in await mysql.execute(query)
        ]

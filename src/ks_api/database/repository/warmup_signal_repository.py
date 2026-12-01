"""Durable dedup for warmup incoming signals."""

from __future__ import annotations

from datetime import datetime

import peewee

from ks_api.database.model.warmup import WarmupSignalModel
from ks_api.database.mysql import mysql


class WarmupSignalRepository:
    async def create_if_new(
        self,
        *,
        account_id: int,
        source: str,
        scope: str,
        payload: dict,
        dedup_key: str,
        observed_at: datetime,
    ) -> bool:
        try:
            await mysql.create(
                WarmupSignalModel,
                account_id=account_id,
                source=source,
                scope=scope,
                payload=payload,
                dedup_key=dedup_key,
                observed_at=observed_at,
            )
        except peewee.IntegrityError:
            return False
        return True

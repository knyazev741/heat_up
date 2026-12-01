"""Discover KS GO accounts into permanent warmup Programs."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ks_api.application.warmup.programs import EnrollWarmupAccountUseCase


class AccountDiscoveryClient(Protocol):
    async def list_accounts(self, **filters): ...


class WarmupAccountDiscovery(Protocol):
    async def ensure_enrolled(self, account_id: int, created_at: datetime | None = None) -> None: ...


class WarmupAccountDiscoveryService(WarmupAccountDiscovery):
    def __init__(
        self,
        *,
        ks_go: AccountDiscoveryClient,
        enroll: EnrollWarmupAccountUseCase,
        page_size: int = 100,
        enforce_at: datetime | None = None,
    ) -> None:
        self._ks_go = ks_go
        self._enroll = enroll
        self._page_size = page_size
        self._enforce_at = enforce_at

    async def ensure_enrolled(self, account_id: int, created_at: datetime | None = None) -> None:
        legacy = self._enforce_at is not None and (created_at is None or created_at < self._enforce_at)
        await self._enroll.execute(account_id=account_id, legacy=legacy)

    async def discover_active(self) -> list[int]:
        discovered: list[int] = []
        limit = self._page_size
        offset = 0
        while True:
            page = await self._ks_go.list_accounts(
                status="active",
                spamblock="none",
                frozen=False,
                limit=limit,
                offset=offset,
            )
            items = list(page.items or [])
            if not items:
                break
            for item in items:
                await self.ensure_enrolled(item.id, created_at=getattr(item, "created_at", None))
                discovered.append(item.id)
            if len(items) < limit:
                break
            offset += limit
        return discovered

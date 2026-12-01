from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from ks_api.application.warmup.discovery import WarmupAccountDiscoveryService


@pytest.mark.asyncio
async def test_discovery_enrolls_all_active_accounts_once() -> None:
    ks_go = AsyncMock()
    ks_go.list_accounts = AsyncMock(
        side_effect=[
            SimpleNamespace(items=[SimpleNamespace(id=10), SimpleNamespace(id=20)], total=4),
            SimpleNamespace(items=[SimpleNamespace(id=30), SimpleNamespace(id=40)], total=4),
            SimpleNamespace(items=[], total=4),
        ]
    )
    enroll = AsyncMock()
    service = WarmupAccountDiscoveryService(ks_go=ks_go, enroll=enroll, page_size=2)

    discovered = await service.discover_active()

    assert discovered == [10, 20, 30, 40]
    assert enroll.execute.await_count == 4
    assert [call.kwargs["account_id"] for call in enroll.execute.call_args_list] == [10, 20, 30, 40]
    assert ks_go.list_accounts.await_count == 3


@pytest.mark.asyncio
async def test_ensure_enrolled_is_idempotent_at_use_case_boundary() -> None:
    enroll = AsyncMock()
    service = WarmupAccountDiscoveryService(ks_go=AsyncMock(), enroll=enroll)

    await service.ensure_enrolled(42)

    enroll.execute.assert_awaited_once_with(account_id=42, legacy=False)


@pytest.mark.asyncio
async def test_discovery_marks_accounts_before_cutoff_as_legacy() -> None:
    enroll = AsyncMock()
    cutoff = datetime(2026, 1, 1, tzinfo=UTC)
    service = WarmupAccountDiscoveryService(ks_go=AsyncMock(), enroll=enroll, enforce_at=cutoff)

    await service.ensure_enrolled(42, created_at=cutoff - timedelta(days=1))
    await service.ensure_enrolled(43, created_at=cutoff + timedelta(days=1))

    assert enroll.execute.call_args_list[0].kwargs["legacy"] is True
    assert enroll.execute.call_args_list[1].kwargs["legacy"] is False

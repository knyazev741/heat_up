"""Readiness port used by account selection for orders."""

from __future__ import annotations

from typing import Protocol


class AccountReadinessPolicy(Protocol):
    async def is_eligible(self, account_id: int) -> bool: ...

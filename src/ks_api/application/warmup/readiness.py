"""Warmup readiness policy for order account acquisition."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.application.orders.services.account_readiness import AccountReadinessPolicy
from warmup_sqlite import WarmupProgramRepository
from ks_core.schema.warmup import ReadinessDecisionKind, WarmupProgramState


class WarmupReadinessPolicy(AccountReadinessPolicy):
    def __init__(self, *, programs: WarmupProgramRepository, enforce: bool, legacy_permission: bool = False) -> None:
        self._programs = programs
        self._enforce = enforce
        self._legacy_permission = legacy_permission

    async def is_eligible(self, account_id: int) -> bool:
        if not self._enforce:
            return True
        program = await self._programs.get_by_account_id(account_id)
        if program is None:
            return False
        if program.state == WarmupProgramState.LEGACY_REVIEW:
            return self._legacy_permission
        if program.state != WarmupProgramState.READY or program.decision is None:
            return False
        return program.decision.kind == ReadinessDecisionKind.ELIGIBLE and program.decision.valid_until > datetime.now(
            UTC
        )

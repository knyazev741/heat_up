"""Apply account incidents even when no active order owns the account."""

from __future__ import annotations

from datetime import UTC, datetime

from warmup_sqlite import WarmupProgramRepository
from warmup_sqlite import WarmupOutboxRepository
from ks_api.database.uow.unit_of_work import unit_of_work
from ks_api.domain.warmup.readiness import WarmupReadinessDomainService
from ks_core.schema.warmup import WarmupCloseCause, WarmupProgram, WarmupProgramState


class WarmupIncidentService:
    def __init__(
        self,
        *,
        programs: WarmupProgramRepository,
        domain: WarmupReadinessDomainService,
        outbox: WarmupOutboxRepository,
    ) -> None:
        self._programs = programs
        self._domain = domain
        self._outbox = outbox

    async def apply(self, *, account_id: int, kind: str) -> WarmupProgram | None:
        program = await self._programs.get_by_account_id(account_id)
        if program is None:
            return None
        if kind in {"spamblock", "frozen"} and program.state in {
            WarmupProgramState.INCIDENT_HOLD,
            WarmupProgramState.CLOSED,
        }:
            # A closed program must never transition back into incident hold.
            return program
        if kind == "deleted" and program.state == WarmupProgramState.CLOSED:
            return program
        async with unit_of_work():
            if kind == "deleted":
                updated = self._domain.close(program, WarmupCloseCause.DELETED, datetime.now(UTC))
            elif kind in {"spamblock", "frozen"}:
                updated = self._domain.enter_incident_hold(program, datetime.now(UTC))
            else:
                return None
            saved = await self._programs.save(updated, expected_state_version=updated.state_version)
            await self._outbox.create(
                aggregate_id=str(account_id),
                revision=saved.state_version,
                event_type=f"warmup.incident.{kind}",
                payload={"account_id": account_id, "kind": kind, "state": saved.state.value},
                dedup_key=f"warmup:incident:{account_id}:{kind}:{saved.state_version}",
            )
            return saved

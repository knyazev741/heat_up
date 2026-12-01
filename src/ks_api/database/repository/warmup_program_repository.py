"""WarmupProgram repository; the only code touching its ORM model."""

from __future__ import annotations

from datetime import UTC, datetime

from ks_api.database.mappers.warmup_program_mapper import WarmupProgramMapper
from ks_api.database.model.warmup import WarmupProgramModel
from ks_api.database.mysql import mysql
from ks_api.domain.warmup.errors import (
    WarmupConcurrencyError,
    WarmupDuplicateError,
    WarmupProgramNotFoundError,
)
from ks_core.schema.warmup import WarmupProgram, WorkMode


class WarmupProgramRepository:
    def __init__(self, model: type[WarmupProgramModel] = WarmupProgramModel) -> None:
        self._model = model
        self._mapper = WarmupProgramMapper()

    async def get_by_account_id(self, account_id: int) -> WarmupProgram | None:
        query = self._model.select().where(self._model.account_id == account_id)
        result = await mysql.first(query)
        return self._mapper.to_dto(result) if result else None

    async def get_or_raise(self, account_id: int) -> WarmupProgram:
        program = await self.get_by_account_id(account_id)
        if program is None:
            raise WarmupProgramNotFoundError("program_not_found", account_id=account_id)
        return program

    async def create(self, program: WarmupProgram) -> WarmupProgram:
        existing = await self.get_by_account_id(program.account_id)
        if existing is not None:
            raise WarmupDuplicateError("program_already_exists", account_id=program.account_id)
        await mysql.create(self._model, **self._mapper.to_storage(program))
        return await self.get_or_raise(program.account_id)

    async def save(self, program: WarmupProgram, *, expected_state_version: int) -> WarmupProgram:
        data = self._mapper.to_storage(program)
        data["state_version"] = expected_state_version + 1
        data["updated_at"] = datetime.now(UTC).replace(tzinfo=None)
        rowcount = await mysql.execute(
            self._model.update(data).where(
                (self._model.account_id == program.account_id) & (self._model.state_version == expected_state_version)
            )
        )
        if rowcount == 0:
            raise WarmupConcurrencyError(
                "state_version_conflict",
                account_id=program.account_id,
                expected_state_version=expected_state_version,
            )
        return await self.get_or_raise(program.account_id)

    async def get_attached_work_states(self) -> dict[int, tuple[WorkMode, int]]:
        query = self._model.select(self._model.account_id, self._model.work_mode, self._model.work_fence).where(
            self._model.work_mode != WorkMode.NO_WORK.value
        )
        return {row.account_id: (WorkMode(row.work_mode), row.work_fence) for row in await mysql.execute(query)}

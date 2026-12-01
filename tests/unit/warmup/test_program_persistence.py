import pytest

from ks_api.database.mappers.warmup_program_mapper import WarmupProgramMapper
from ks_api.database.model.warmup import WarmupProgramModel
from ks_api.database.mysql import mysql
from ks_api.database.repository.warmup_program_repository import WarmupProgramRepository
from ks_api.domain.warmup.errors import WarmupConcurrencyError
from ks_core.schema.warmup import WorkMode, WorkType

from .helpers import make_decision, make_program


def test_program_mapper_round_trip_preserves_decision_work_and_cas_fields() -> None:
    mapper = WarmupProgramMapper()
    original = make_program(
        work_mode=WorkMode.PASSIVE_SHARED,
        work_type=WorkType.ORDER,
        work_id=1001,
        state_version=7,
        decision=make_decision(decision_id=99),
    )

    restored = mapper.to_dto(WarmupProgramModel(**mapper.to_storage(original)))

    assert restored.account_id == original.account_id
    assert restored.work_id == 1001
    assert restored.work_mode == WorkMode.PASSIVE_SHARED
    assert restored.state_version == 7
    assert restored.decision is not None
    assert restored.decision.decision_id == 99
    assert restored.decision.blockers == ()
    assert restored.behavior_id == restored.original_behavior_id


@pytest.mark.asyncio
async def test_save_rejects_stale_state_version_instead_of_overwriting() -> None:
    repository = WarmupProgramRepository()
    program = make_program(state_version=4)

    async def no_rows_updated(_query) -> int:
        return 0

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(mysql, "execute", no_rows_updated)

    with pytest.raises(WarmupConcurrencyError) as exc:
        await repository.save(program, expected_state_version=3)

    assert exc.value.reason_code == "state_version_conflict"
    monkeypatch.undo()


@pytest.mark.asyncio
async def test_save_increments_state_version_on_success() -> None:
    repository = WarmupProgramRepository()
    program = make_program(state_version=4)
    stored = WarmupProgramModel(**WarmupProgramMapper().to_storage(program))
    stored.state_version = 5

    async def one_row_updated(_query) -> int:
        return 1

    async def return_stored(_query):
        return stored

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(mysql, "execute", one_row_updated)
    monkeypatch.setattr(mysql, "first", return_stored)

    saved = await repository.save(program, expected_state_version=4)

    assert saved.state_version == 5
    monkeypatch.undo()

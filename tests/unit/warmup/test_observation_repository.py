from datetime import UTC, datetime

import pytest

from ks_api.application.warmup.observations import RecordWarmupTargetObservationUseCase
from ks_api.database.model.warmup import WarmupTargetObservationModel
from ks_api.database.mysql import init_db, mysql, peewee_database
from ks_api.database.repository.warmup_observation_repository import WarmupTargetObservationRepository


@pytest.mark.asyncio
async def test_target_observation_is_durable_and_queryable() -> None:
    await init_db()
    repo = WarmupTargetObservationRepository()
    account_id = 424245
    target_id = 424246
    with peewee_database:
        await mysql.execute(WarmupTargetObservationModel.delete().where(WarmupTargetObservationModel.account_id == account_id))
        observed = await RecordWarmupTargetObservationUseCase(observations=repo).execute(
            account_id=account_id,
            target_id=target_id,
            context={"post_id": 777, "topic": "technology"},
            observed_at=datetime.now(UTC),
        )
        assert observed.id is not None

        rows = await repo.list_for_target(account_id=account_id, target_id=target_id)
        assert len(rows) == 1
        assert rows[0].context["topic"] == "technology"

        await mysql.execute(WarmupTargetObservationModel.delete().where(WarmupTargetObservationModel.account_id == account_id))

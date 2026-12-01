from datetime import UTC, datetime

import pytest

from ks_api.database.model.warmup import WarmupExperimentAssignmentModel
from ks_api.database.mysql import init_db, mysql, peewee_database
from ks_api.database.repository.warmup_experiment_repository import WarmupExperimentRepository
from ks_api.domain.warmup.errors import WarmupDuplicateError
from ks_core.schema.warmup import WarmupExperimentArm


@pytest.mark.asyncio
async def test_experiment_assignment_is_durable_and_conflict_is_rejected() -> None:
    await init_db()
    repo = WarmupExperimentRepository()
    account_id = 424244
    with peewee_database:
        await mysql.execute(WarmupExperimentAssignmentModel.delete().where(WarmupExperimentAssignmentModel.account_id == account_id))
        now = datetime.now(UTC)
        first = await repo.get_or_assign(
            account_id=account_id,
            experiment_id="warmup_effectiveness_v1",
            arm=WarmupExperimentArm.PASSIVE,
            strata={"bucket": 20},
            assigned_at=now,
        )
        same = await repo.get_or_assign(
            account_id=account_id,
            experiment_id="warmup_effectiveness_v1",
            arm=WarmupExperimentArm.PASSIVE,
            strata={"bucket": 20},
            assigned_at=now,
        )
        assert same.id == first.id
        assert same.arm == WarmupExperimentArm.PASSIVE

        with pytest.raises(WarmupDuplicateError):
            await repo.get_or_assign(
                account_id=account_id,
                experiment_id="warmup_effectiveness_v1",
                arm=WarmupExperimentArm.CONTROL,
                strata={"bucket": 5},
                assigned_at=now,
            )

        await mysql.execute(WarmupExperimentAssignmentModel.delete().where(WarmupExperimentAssignmentModel.account_id == account_id))

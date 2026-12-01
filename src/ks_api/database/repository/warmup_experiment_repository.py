"""Durable experiment arm assignments for control and treatment cohorts."""

from __future__ import annotations

from datetime import datetime

from ks_api.database.model.warmup import WarmupExperimentAssignmentModel
from ks_api.database.mysql import mysql
from ks_api.domain.warmup.errors import WarmupDuplicateError
from ks_core.schema.warmup import WarmupExperimentArm, WarmupExperimentAssignment


class WarmupExperimentRepository:
    async def get_or_assign(
        self,
        *,
        account_id: int,
        experiment_id: str,
        arm: WarmupExperimentArm,
        strata: dict,
        assigned_at: datetime,
    ) -> WarmupExperimentAssignment:
        existing = await mysql.first(
            WarmupExperimentAssignmentModel.select().where(WarmupExperimentAssignmentModel.account_id == account_id)
        )
        if existing is not None:
            if existing.experiment_id != experiment_id or existing.arm != arm.value:
                raise WarmupDuplicateError(
                    "experiment_assignment_conflict",
                    account_id=account_id,
                    existing_arm=existing.arm,
                    requested_arm=arm.value,
                )
            return WarmupExperimentAssignment(
                id=existing.id,
                account_id=account_id,
                experiment_id=existing.experiment_id,
                arm=WarmupExperimentArm(existing.arm),
                strata=existing.strata,
                assigned_at=existing.assigned_at,
            )
        created = await mysql.create(
            WarmupExperimentAssignmentModel,
            account_id=account_id,
            experiment_id=experiment_id,
            arm=arm.value,
            strata=strata,
            assigned_at=assigned_at,
        )
        return WarmupExperimentAssignment(
            id=created.id,
            account_id=account_id,
            experiment_id=experiment_id,
            arm=arm,
            strata=strata,
            assigned_at=assigned_at,
        )

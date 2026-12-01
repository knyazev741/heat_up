from datetime import UTC, datetime, timedelta

import pytest

from ks_api.application.warmup.content import (
    AssignWarmupModelsUseCase,
    DiscoverWarmupTargetUseCase,
    GetApprovedWarmupKnowledgeQuery,
    GetWarmupModelAssignmentQuery,
    ListWarmupTargetsQuery,
)
from ks_api.database.model.warmup import WarmupKnowledgeItemModel, WarmupModelAssignmentModel, WarmupTargetModel
from ks_api.database.mysql import init_db, mysql, peewee_database
from ks_api.database.repository.warmup_content_repository import (
    WarmupKnowledgeRepository,
    WarmupModelAssignmentRepository,
    WarmupTargetRepository,
)
from ks_core.schema.warmup import ModelAssignment, ModelProfile, ModelRole, WarmupTarget


@pytest.mark.asyncio
async def test_target_knowledge_and_model_assignment_repositories_on_real_schema() -> None:
    await init_db()
    now = datetime.now(UTC)
    account_id = 424242
    topic = "test-warmup-topic"
    with peewee_database:
        await mysql.execute(WarmupKnowledgeItemModel.delete().where(WarmupKnowledgeItemModel.topic == topic))
        await mysql.execute(WarmupTargetModel.delete().where(WarmupTargetModel.account_id == account_id))
        await mysql.execute(WarmupModelAssignmentModel.delete().where(WarmupModelAssignmentModel.account_id == account_id))
        await mysql.create(
            WarmupKnowledgeItemModel,
            version=2,
            topic=topic,
            locale="ru",
            content="Проверенный ответ",
            applicability="Только тестовый контекст",
            source_ref="docs/test",
            review_state="APPROVED",
            risk_level="low",
            valid_from=now - timedelta(minutes=1),
            valid_until=now + timedelta(hours=1),
        )
        target = await DiscoverWarmupTargetUseCase(targets=WarmupTargetRepository()).execute(
            WarmupTarget(
                account_id=account_id,
                peer_id=-100424242,
                peer_type="channel",
                username="warmup_test",
                status="ELIGIBLE",
                language="ru",
                topics=["technology"],
                discussion_allowed=True,
                membership="joined",
                created_at=now,
                updated_at=now,
            )
        )
        assert target.id is not None

        targets = await ListWarmupTargetsQuery(targets=WarmupTargetRepository()).execute(
            account_id=account_id,
            interest="technology",
        )
        assert len(targets) == 1

        knowledge = await GetApprovedWarmupKnowledgeQuery(knowledge=WarmupKnowledgeRepository()).execute(
            topic=topic,
            locale="ru",
            now=now,
        )
        assert knowledge.version == 2
        assert knowledge.review_state == "APPROVED"

        assignment = ModelAssignment(
            planner=ModelProfile(
                profile_id="planner-test",
                role=ModelRole.PLANNER,
                provider="test",
                model="planner-model",
                options={"temperature": 0.1},
                prompt_version="p1",
                schema_version="s1",
                timeout_seconds=10,
            ),
            writer=ModelProfile(
                profile_id="writer-test",
                role=ModelRole.WRITER,
                provider="test",
                model="writer-model",
                options={"temperature": 0.9},
                prompt_version="w1",
                schema_version="w1",
                timeout_seconds=5,
            ),
        )
        await AssignWarmupModelsUseCase(assignments=WarmupModelAssignmentRepository()).execute(
            account_id=account_id,
            assignment=assignment,
        )
        restored = await GetWarmupModelAssignmentQuery(assignments=WarmupModelAssignmentRepository()).execute(
            account_id=account_id
        )
        assert restored.planner.model == "planner-model"
        assert restored.writer.model == "writer-model"
        assert restored.writer.timeout_seconds == 5

        await mysql.execute(WarmupKnowledgeItemModel.delete().where(WarmupKnowledgeItemModel.topic == topic))
        await mysql.execute(WarmupTargetModel.delete().where(WarmupTargetModel.account_id == account_id))
        await mysql.execute(WarmupModelAssignmentModel.delete().where(WarmupModelAssignmentModel.account_id == account_id))

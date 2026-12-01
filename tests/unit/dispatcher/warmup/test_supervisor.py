from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from ks_go_sdk_python import models

from ks_core.schema.warmup import WarmupActionOutcome, WorkMode, WorkType
from ks_dispatcher.task_subscriber import TerminalNotReached
from ks_dispatcher.warmup.coordinator import AccountWorkCoordinator
from ks_dispatcher.warmup.supervisor import WarmupSupervisor


class FakeApi:
    def __init__(self, episodes, knowledge=None):
        self.episodes = episodes
        self.knowledge = knowledge
        self.admissions = []
        self.submitted = []
        self.outcomes = []
        self.one_shots = []
        self.noop_episodes = []
        self.observations = []

    async def warmup_due(self, *, now, limit):
        return self.episodes

    async def warmup_admit_action(self, **kwargs):
        self.admissions.append(kwargs)
        return {"request_id": kwargs["request_id"], "state": "reserved"}

    async def warmup_submitted(self, **kwargs):
        self.submitted.append(kwargs)
        return {"state": "submitted"}

    async def warmup_outcome(self, **kwargs):
        self.outcomes.append(kwargs)
        return {"state": "completed"}

    async def warmup_knowledge(self, *, topic: str, locale: str) -> dict | None:
        return self.knowledge

    async def warmup_one_shot(self, **kwargs):
        self.one_shots.append(kwargs)
        return {"state": "ONE_SHOT_COMPLETE"}

    async def warmup_episode_noop(self, **kwargs):
        self.noop_episodes.append(kwargs)
        return {"state": "noop"}

    async def warmup_observe_target(self, **kwargs):
        self.observations.append(kwargs)
        return {"state": "observed"}

    async def warmup_unknown(self, *, now, limit):
        return getattr(self, "unknown", [])

    async def warmup_reconcile_unknown(self, **kwargs):
        self.reconciled = getattr(self, "reconciled", [])
        self.reconciled.append(kwargs)
        return {"state": "reconciled"}


class FakeKsGo:
    def __init__(self, body=None, unknown=False):
        self.body = body
        self.unknown = unknown
        self.created = []

    async def create_task(self, **kwargs):
        self.created.append(kwargs)
        return self.body

    async def get_task(self, *, task_uuid):
        if self.unknown:
            raise TerminalNotReached("unknown result")
        return self.body

    async def get_by_request(self, *, request_id):
        if self.unknown:
            raise TerminalNotReached("unknown result")
        return self.body


def body(method: str, request_id, peer):
    common = {
        "id": uuid4(),
        "request_id": request_id,
        "method": method,
        "status": models.TaskStatus.COMPLETED,
        "priority": models.TaskPriority.NORMAL,
        "created_at": datetime.now(UTC),
    }
    if method == "getChatHistory":
        return models.TaskBodyGetChatHistoryResult(
            **common,
            result=models.GetChatHistoryResult(messages=[], count=0),
        )
    return models.TaskBodySendMessageResult(
        **common,
        result=models.SendMessageResult(message_id=123, sent=True, target=models.Target(peer=peer)),
    )


async def coordinator() -> AccountWorkCoordinator:
    result = AccountWorkCoordinator()
    await result.attach(
        account_id=42,
        work_id=1001,
        work_type=WorkType.ORDER,
        work_mode=WorkMode.PASSIVE_SHARED,
        work_fence=1,
    )
    return result


def episode(goal: str, *, request_id=None):
    return {
        "episode_uuid": str(request_id or uuid4()),
        "account_id": 42,
        "work_fence": 1,
        "goal": goal,
        "origin": "warmup_shared",
        "coexistence_policy": "passive_shared",
        "target": {"target_id": 9001, "peer": {"id": -100123, "type": "channel"}, "message_id": 777, "topic_id": 88},
    }


@pytest.mark.asyncio
async def test_read_updates_creates_one_task_and_records_success() -> None:
    api = FakeApi([episode("read_updates")])
    ks_go = FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel")))
    coordinator_instance = await coordinator()
    supervisor = WarmupSupervisor(
        api=api,
        coordinator=coordinator_instance,
        ks_go=ks_go,
        writer=None,
        poll_sec=0.01,
    )

    await supervisor._tick()

    assert len(ks_go.created) == 1
    assert ks_go.created[0]["metadata"]["origin"] == "warmup_shared"
    assert len(api.submitted) == 1
    assert api.outcomes[0]["outcome"] == WarmupActionOutcome.SUCCEEDED.value
    assert (await coordinator_instance.snapshot(account_id=42)).running_origin is None
    assert api.observations[0]["target_id"] == 9001


class StaticWriter:
    def __init__(self) -> None:
        self.requests = []

    async def write(self, request):
        self.requests.append(request)
        return "Короткий комментарий"


@pytest.mark.asyncio
async def test_post_comment_uses_independent_writer_and_message_ids() -> None:
    writer = StaticWriter()
    api = FakeApi([episode("comment_on_post")])
    ks_go = FakeKsGo(body=body("sendMessage", uuid4(), models.Peer(id=-100123, type="channel")))
    supervisor = WarmupSupervisor(
        api=api,
        coordinator=await coordinator(),
        ks_go=ks_go,
        writer=writer,
        poll_sec=0.01,
    )

    await supervisor._tick()

    assert len(writer.requests) == 1
    assert len(ks_go.created) == 1
    task = ks_go.created[0]["task"]
    assert task.payload.reply_to_msg_id == 777
    assert task.payload.top_msg_id == 88
    assert task.payload.text.text == "Короткий комментарий"
    assert api.one_shots[0]["root_message_id"] == 777


@pytest.mark.asyncio
async def test_pending_work_prevents_background_submit() -> None:
    api = FakeApi([episode("read_updates")])
    ks_go = FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel")))
    coordinator_instance = await coordinator()
    await coordinator_instance.mark_work_pending(account_id=42, work_fence=1)
    supervisor = WarmupSupervisor(api=api, coordinator=coordinator_instance, ks_go=ks_go, poll_sec=0.01)

    await supervisor._tick()

    assert ks_go.created == []
    assert api.submitted == []


@pytest.mark.asyncio
async def test_unknown_outcome_is_recorded_without_second_submit() -> None:
    api = FakeApi([episode("read_updates")])
    ks_go = FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel")), unknown=True)
    supervisor = WarmupSupervisor(api=api, coordinator=await coordinator(), ks_go=ks_go, poll_sec=0.01)

    await supervisor._tick()

    assert api.outcomes[0]["outcome"] == WarmupActionOutcome.UNKNOWN.value
    assert api.outcomes[0]["task_error"]["type"] == "EXECUTION_OUTCOME_UNKNOWN"
    assert len(ks_go.created) == 1


@pytest.mark.asyncio
async def test_null_writer_means_no_comment_and_no_task() -> None:
    api = FakeApi([episode("comment_on_post")])
    ks_go = FakeKsGo(body=body("sendMessage", uuid4(), models.Peer(id=-100123, type="channel")))
    supervisor = WarmupSupervisor(api=api, coordinator=await coordinator(), ks_go=ks_go, writer=None, poll_sec=0.01)

    await supervisor._tick()

    assert ks_go.created == []
    assert api.submitted == []
    assert api.noop_episodes[0]["reason"] == "writer_unavailable"


@pytest.mark.asyncio
async def test_remaining_action_payloads_match_ks_go_schemas() -> None:
    supervisor = WarmupSupervisor(
        api=FakeApi([]),
        coordinator=await coordinator(),
        ks_go=FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel"))),
        writer=StaticWriter(),
        poll_sec=0.01,
    )
    target = episode("read_updates")["target"] | {"options": ["0", "2"]}

    join = await supervisor._build_task(
        goal="join_target", target=target, account_id=42, episode_uuid="e1", request_id="r1", work_fence=1
    )
    leave = await supervisor._build_task(
        goal="leave_target", target=target, account_id=42, episode_uuid="e2", request_id="r2", work_fence=1
    )
    mark = await supervisor._build_task(
        goal="mark_read", target=target, account_id=42, episode_uuid="e3", request_id="r3", work_fence=1
    )
    vote = await supervisor._build_task(
        goal="vote_poll", target=target, account_id=42, episode_uuid="e4", request_id="r4", work_fence=1
    )
    question = await supervisor._build_task(
        goal="clarify_question", target=target, account_id=42, episode_uuid="e5", request_id="r5", work_fence=1
    )

    assert isinstance(join, models.JoinChatTask)
    assert isinstance(leave, models.LeaveChatTask)
    assert isinstance(mark, models.ReadHistoryTask)
    assert mark.payload.max_id == 777
    assert isinstance(vote, models.SendVoteTask)
    assert vote.payload.options == ["0", "2"]
    assert isinstance(question, models.SendMessageTask)


@pytest.mark.asyncio
async def test_join_is_not_allowed_in_passive_shared_mode() -> None:
    api = FakeApi([episode("join_target")])
    ks_go = FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel")))
    supervisor = WarmupSupervisor(api=api, coordinator=await coordinator(), ks_go=ks_go, poll_sec=0.01)

    await supervisor._tick()

    assert api.admissions == []
    assert ks_go.created == []


@pytest.mark.asyncio
async def test_transport_error_marks_unknown_not_failed() -> None:
    api = FakeApi([episode("read_updates")])
    ks_go = FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel")))
    ks_go.create_task = AsyncMock(side_effect=httpx.ConnectError("lost response"))
    supervisor = WarmupSupervisor(api=api, coordinator=await coordinator(), ks_go=ks_go, poll_sec=0.01)

    await supervisor._tick()

    assert api.outcomes[0]["outcome"] == WarmupActionOutcome.UNKNOWN.value
    assert api.outcomes[0]["task_error"]["type"] == "EXECUTION_OUTCOME_UNKNOWN"


@pytest.mark.asyncio
async def test_unknown_is_reconciled_by_same_request_id_without_new_submit() -> None:
    request_id = uuid4()
    task_id = uuid4()
    api = FakeApi([])
    api.unknown = [{"request_id": str(request_id), "ks_go_task_uuid": str(task_id)}]
    known_body = body("getChatHistory", task_id, models.Peer(id=-100123, type="channel")).model_copy(update={"id": task_id})
    ks_go = FakeKsGo(body=known_body)
    supervisor = WarmupSupervisor(api=api, coordinator=await coordinator(), ks_go=ks_go, poll_sec=0.01)

    await supervisor._tick()

    assert api.reconciled[0]["request_id"] == str(request_id)
    assert api.reconciled[0]["ks_go_task_uuid"] == str(task_id)
    assert api.reconciled[0]["outcome"] == WarmupActionOutcome.RECONCILED_SUCCESS.value
    assert ks_go.created == []


@pytest.mark.asyncio
async def test_shared_kill_switch_blocks_submission() -> None:
    api = FakeApi([episode("read_updates")])
    ks_go = FakeKsGo(body=body("getChatHistory", uuid4(), models.Peer(id=-100123, type="channel")))
    supervisor = WarmupSupervisor(
        api=api, coordinator=await coordinator(), ks_go=ks_go, enabled_shared=False, poll_sec=0.01
    )

    await supervisor._tick()

    assert api.admissions == []
    assert ks_go.created == []


@pytest.mark.asyncio
async def test_community_kill_switch_blocks_public_text_but_allows_read() -> None:
    comment = episode("comment_on_post")
    read = episode("read_updates")
    for item in (comment, read):
        item["coexistence_policy"] = "community"
        item["work_fence"] = 0
    api = FakeApi([comment, read])
    ks_go = FakeKsGo(body=body("sendMessage", uuid4(), models.Peer(id=-100123, type="channel")))
    supervisor = WarmupSupervisor(
        api=api,
        coordinator=AccountWorkCoordinator(),
        ks_go=ks_go,
        writer=StaticWriter(),
        enabled_community=False,
        poll_sec=0.01,
    )

    await supervisor._tick()

    assert len(ks_go.created) == 1
    assert ks_go.created[0]["task"].method == "getChatHistory"


@pytest.mark.asyncio
async def test_answer_question_requires_approved_knowledge() -> None:
    target = episode("answer_question")
    target["incoming_message_id"] = 901
    target["coexistence_policy"] = "community"
    target["work_fence"] = 0
    api = FakeApi([target], knowledge=None)
    ks_go = FakeKsGo(body=body("sendMessage", uuid4(), models.Peer(id=-100123, type="channel")))
    supervisor = WarmupSupervisor(
        api=api, coordinator=AccountWorkCoordinator(), ks_go=ks_go, writer=StaticWriter(), poll_sec=0.01
    )

    await supervisor._tick()
    assert api.admissions == []
    assert ks_go.created == []

    api.knowledge = {"id": 10, "version": 3, "topic": "answer_question", "review_state": "APPROVED"}
    await supervisor._tick()
    assert len(ks_go.created) == 1

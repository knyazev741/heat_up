import json
import uuid

import httpx
import pytest
from ks_go_sdk_python import KsGoSettings, models

from ks_dispatcher.warmup.ks_go_client import WarmupKsGoClient


@pytest.mark.asyncio
async def test_create_task_preserves_request_id_metadata_and_typed_response() -> None:
    request_id = str(uuid.uuid4())
    task_id = str(uuid.uuid4())

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["request_id"] == request_id
        assert payload["metadata"]["origin"] == "warmup_shared"
        assert payload["metadata"]["work_fence"] == 7
        assert payload["task"]["method"] == "getChatHistory"
        return httpx.Response(
            200,
            json={
                "id": task_id,
                "request_id": request_id,
                "method": "getChatHistory",
                "status": "pending",
                "priority": "normal",
                "created_at": "2026-11-25T12:00:00Z",
            },
        )

    client = WarmupKsGoClient(
        settings=KsGoSettings(api_key="dummy", base_url="http://ksgo.test"),
        transport=httpx.MockTransport(handler),
    )
    task = await client.create_task(
        account_id=42,
        task=models.GetChatHistoryTask(
            payload=models.GetChatHistoryPayload(
                target=models.Target(peer=models.Peer(id=-100123, type="channel")),
                limit=5,
            )
        ),
        request_id=request_id,
        metadata={"origin": "warmup_shared", "work_fence": 7},
    )

    assert str(task.id) == task_id
    assert task.method == "getChatHistory"
    assert task.status == models.TaskStatus.PENDING


@pytest.mark.asyncio
async def test_get_by_request_uses_reconciliation_endpoint() -> None:
    request_id = str(uuid.uuid4())
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "id": str(uuid.uuid4()),
                "request_id": request_id,
                "method": "getChatHistory",
                "status": "pending",
                "priority": "normal",
                "created_at": "2026-11-25T12:00:00Z",
            },
        )

    client = WarmupKsGoClient(
        settings=KsGoSettings(api_key="dummy", base_url="http://ksgo.test"),
        transport=httpx.MockTransport(handler),
    )
    await client.get_by_request(request_id=request_id)

    assert seen == [f"http://ksgo.test/api/tasks/by-request/{request_id}"]

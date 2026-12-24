"""KS GO task identity is preserved in warmup action evidence."""

from __future__ import annotations

import pytest

from ks_go_executor import join_chat, read_messages


class _HistoryClient:
    async def get_chat_history_task(self, account_id, username, *, limit):
        return {
            "id": "history-task-1",
            "result": {"messages": [{"message": {"id": 55, "text": "post"}, "target_channel": {"id": 100}}]},
        }

    async def read_history_task(self, account_id, username, max_id):
        assert max_id == 55
        return {"id": "read-task-2", "result": {"success": True}}


class _MutationClient:
    async def run_task(self, account_id, method, payload, **kwargs):
        assert method == "joinChat"
        self.payload = payload
        return {
            "id": "join-task-3",
            "result": {"joined": True, "already_member": False},
        }


@pytest.mark.asyncio
async def test_read_action_contains_read_history_task_uuid() -> None:
    result = await read_messages(_HistoryClient(), 1159, "@habr_com", limit=1)
    assert result["status"] == "completed"
    assert result["messages_read"] == 1
    assert result["_ks_go_task_uuid"] == "read-task-2"


@pytest.mark.asyncio
async def test_join_action_contains_task_uuid() -> None:
    result = await join_chat(_MutationClient(), 1159, "@habr_com")
    assert result["joined"] is True
    assert result["_ks_go_task_uuid"] == "join-task-3"


class _CommentClient:
    def __init__(self):
        self.payload = None

    async def run_task(self, account_id, method, payload, **kwargs):
        self.method = method
        self.payload = payload
        return {"id": "comment-task-4", "result": {"sent": True, "message_id": 99}}


@pytest.mark.asyncio
async def test_comment_uses_parsed_text_object() -> None:
    from ks_go_executor import send_comment

    client = _CommentClient()
    result = await send_comment(client, 1159, "@JDM_Live", "Контекстный ответ", reply_to_msg_id=12292)
    assert client.payload["text"] == {"text": "Контекстный ответ"}
    assert client.payload["reply_to_msg_id"] == 12292
    assert result["sent"] is True
    assert result["_ks_go_task_uuid"] == "comment-task-4"


@pytest.mark.asyncio
async def test_linked_discussion_uses_peer_and_top_message() -> None:
    from ks_go_executor import send_comment

    client = _CommentClient()
    result = await send_comment(
        client,
        1159,
        "@JDM_Live",
        "Контекстный ответ",
        target={"message_id": 12286, "linked_chat_id": 2509548897},
    )
    assert client.payload["target"] == {"domain": "JDM_Live"}
    assert client.payload["comment_to"] == 12286
    assert "reply_to_msg_id" not in client.payload
    assert result["linked_chat_id"] == 2509548897


@pytest.mark.asyncio
async def test_execute_dispatch_passes_linked_target_to_comment(monkeypatch) -> None:
    from ks_go_executor import execute

    client = _CommentClient()

    class ContextClient:
        async def __aenter__(self):
            return client

        async def __aexit__(self, *_args):
            return None

    monkeypatch.setattr("ks_go_executor.KsGoClient", lambda: ContextClient())
    result = await execute(
        "send_comment",
        account_id=1159,
        username="@JDM_Live",
        target={"message_id": 12286, "linked_chat_id": 2509548897},
        text="Контекстный ответ",
    )
    assert client.payload["comment_to"] == 12286
    assert "reply_to_msg_id" not in client.payload
    assert result["message_id"] == 99


@pytest.mark.asyncio
async def test_join_uses_channel_domain_even_with_linked_chat() -> None:
    client = _MutationClient()
    result = await join_chat(
        client,
        1159,
        "@JDM_Live",
        target={"linked_chat_id": 2509548897},
    )
    assert client.payload["target"] == {"domain": "JDM_Live"}
    assert result["joined"] is True
    assert result["_ks_go_task_uuid"] == "join-task-3"



class _AdminRequiredClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def run_task(self, account_id, method, payload, **kwargs):
        from ks_go_client import KsGoError

        raise KsGoError("task_failed:{'error': {'code': 400, 'type': 'CHAT_ADMIN_REQUIRED'}}")


@pytest.mark.asyncio
async def test_admin_required_is_terminal_failure_without_retry(monkeypatch) -> None:
    from ks_go_executor import execute

    monkeypatch.setattr("ks_go_executor.KsGoClient", lambda: _AdminRequiredClient())

    result = await execute(
        "send_comment",
        account_id=1159,
        username="@habr_com",
        target={"message_id": 70282, "linked_chat_id": 1493249585},
        text="Контекстный комментарий",
    )
    assert result["error_type"] == "KS_GO_TASK"
    assert "CHAT_ADMIN_REQUIRED" in result["error"]

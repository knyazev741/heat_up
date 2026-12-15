"""KS GO task mapping for warmup actions.

HitUp submits commands; the KS GO session performs the Telegram operation and
returns a persisted task result. No raw RPC chain is built here.
"""

from __future__ import annotations

import logging
from typing import Any

from ks_go_client import KsGoClient, KsGoError

logger = logging.getLogger(__name__)


def _target(username: str) -> dict[str, str]:
    return {"domain": username.lstrip("@")}


def _message_id(message: dict[str, Any]) -> int:
    raw = message.get("id") or message.get("message_id") or 0
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


async def read_messages(
    client: KsGoClient,
    account_id: int,
    username: str,
    *,
    limit: int = 10,
    mark_read: bool = True,
) -> dict[str, Any]:
    history_task = await client.get_chat_history_task(account_id, username, limit=limit)
    messages = KsGoClient._normalize_history_messages(
        list((history_task.get("result") or {}).get("messages") or [])
    )
    task_uuid = str(history_task.get("id") or "")
    count = len(messages)
    max_id = max((_message_id(m) for m in messages), default=0)
    if mark_read and max_id > 0:
        read_task = await client.read_history_task(account_id, username, max_id)
        task_uuid = str(read_task.get("id") or task_uuid)
    return {
        "status": "completed",
        "messages_read": count,
        "reactions_sent": 0,
        "messages_saved": 0,
        "max_message_id": max_id,
        "_ks_go_task_uuid": task_uuid,
        "latest_messages": [
            {
                "id": _message_id(m),
                "text": str(m.get("text") or m.get("message") or "")[:280],
                "date": m.get("date"),
            }
            for m in messages[:3]
        ],
    }


async def view_profile(client: KsGoClient, account_id: int, username: str) -> dict[str, Any]:
    task = await client.run_task(
        account_id,
        "getFullChannel",
        {"target": _target(username)},
    )
    result = task.get("result") or {}
    about = result.get("about") or result.get("full_chat", {}).get("about")
    return {"status": "completed", "messages_read": 0, "has_about": bool(about), "_ks_go_task_uuid": str(task.get("id") or "")}


async def join_chat(
    client: KsGoClient,
    account_id: int,
    username: str,
    target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target = target or {}
    linked_chat_id = target.get("linked_chat_id")
    if linked_chat_id:
        join_target = {"peer": {"id": int(linked_chat_id), "type": "channel"}}
    else:
        join_target = _target(username)
    task = await client.run_task(account_id, "joinChat", {"target": join_target})
    result = task.get("result") or {}
    return {
        "status": "completed",
        "joined": bool(result.get("joined")),
        "already_member": bool(result.get("already_member")),
        "request_pending": bool(result.get("request_pending")),
        "_ks_go_task_uuid": str(task.get("id") or ""),
    }


async def leave_chat(client: KsGoClient, account_id: int, username: str) -> dict[str, Any]:
    task = await client.run_task(account_id, "leaveChat", {"target": _target(username)})
    result = task.get("result") or {}
    return {"status": "completed", "left": bool(result.get("left")), "_ks_go_task_uuid": str(task.get("id") or "")}


async def send_reaction(
    client: KsGoClient,
    account_id: int,
    username: str,
    message_id: int,
    emoji: str = "👍",
) -> dict[str, Any]:
    task = await client.run_task(
        account_id,
        "sendReaction",
        {
            "target": _target(username),
            "message_id": int(message_id),
            "reactions": [{"emoji": emoji}],
        },
    )
    result = task.get("result") or {}
    return {"status": "completed", "reaction_ok": bool(result.get("success")), "_ks_go_task_uuid": str(task.get("id") or "")}


async def send_comment(
    client: KsGoClient,
    account_id: int,
    username: str,
    text: str,
    *,
    reply_to_msg_id: int | None = None,
    target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target = target or {}
    linked_chat_id = target.get("linked_chat_id")
    if linked_chat_id:
        peer: dict[str, Any] = {"id": int(linked_chat_id), "type": "channel"}
        if target.get("linked_chat_access_hash"):
            peer["access_hash"] = target["linked_chat_access_hash"]
        payload: dict[str, Any] = {
            "target": {"peer": peer},
            "top_msg_id": int(target["message_id"]),
            "text": {"text": text},
        }
    else:
        payload = {"target": _target(username), "text": {"text": text}}
        if reply_to_msg_id:
            payload["reply_to_msg_id"] = int(reply_to_msg_id)
    task = await client.run_task(account_id, "sendMessage", payload)
    result = task.get("result") or {}
    return {
        "status": "completed",
        "sent": bool(result.get("sent")),
        "message_id": result.get("message_id"),
        "_ks_go_task_uuid": str(task.get("id") or ""),
        "linked_chat_id": linked_chat_id,
    }


async def execute(
    action_class: str,
    *,
    account_id: int,
    username: str | None,
    target: dict[str, Any],
    text: str | None = None,
) -> dict[str, Any]:
    if not username:
        return {"error": "target_username_required"}
    async with KsGoClient() as client:
        try:
            if action_class == "read_messages":
                return await read_messages(client, account_id, username)
            if action_class == "view_profile":
                return await view_profile(client, account_id, username)
            if action_class == "join_channel":
                return await join_chat(client, account_id, username, target)
            if action_class == "leave_channel":
                return await leave_chat(client, account_id, username)
            if action_class == "send_reaction":
                return await send_reaction(
                    client,
                    account_id,
                    username,
                    int(target.get("message_id") or 0),
                    target.get("emoji", "👍"),
                )
            if action_class in {"send_message", "send_comment", "dialog_turn"}:
                return await send_comment(
                    client,
                    account_id,
                    username,
                    text or "",
                    reply_to_msg_id=target.get("message_id") or target.get("incoming_message_id"),
                )
        except KsGoError as exc:
            return {"error": str(exc), "error_type": "KS_GO_TASK"}
    return {"error": "unsupported_action_class", "error_type": "UNSUPPORTED"}

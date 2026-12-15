"""Thin KS GO HTTP client: accounts, dialogs and task-based Telegram actions.

KS GO executes Telegram operations; HitUp only submits task commands and reads
their persisted results. The API key is never logged.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

TERMINAL_FAILURES = {"FAILED", "CANCELLED", "TIMEOUT"}


class KsGoError(RuntimeError):
    pass


class KsGoClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._base_url = (base_url or os.getenv("KS_GO_BASE_URL", "")).rstrip("/")
        self._api_key = api_key or os.getenv("KS_GO_API_KEY", "")
        if not self._base_url or not self._api_key:
            raise KsGoError("KS_GO_BASE_URL and KS_GO_API_KEY are required")
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers={"Api-Key": self._api_key, "Content-Type": "application/json"},
            timeout=timeout,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "KsGoClient":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.close()

    async def get_account(self, account_id: int) -> dict[str, Any] | None:
        response = await self._client.get(f"/api/accounts/{account_id}")
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise KsGoError(f"task_create_{response.status_code}:{response.text[:300]}")
        return response.json()

    async def list_dialogs(self, account_id: int) -> list[dict[str, Any]]:
        response = await self._client.get(f"/api/accounts/{account_id}/dialogs/")
        if response.status_code == 404:
            return []
        response.raise_for_status()
        return list(response.json().get("dialogs") or [])

    async def create_task(
        self,
        account_id: int,
        method: str,
        payload: dict[str, Any],
        *,
        deadline_secs: int = 90,
        priority: str = "normal",
    ) -> dict[str, Any]:
        response = await self._client.post(
            "/api/tasks/",
            json={
                "account_id": account_id,
                "task": {"method": method, "payload": payload},
                "deadline_secs": deadline_secs,
                "priority": priority,
            },
        )
        if response.status_code >= 400:
            raise KsGoError(f"task_create_{response.status_code}:{response.text[:300]}")
        return response.json()

    async def get_task(self, task_id: str) -> dict[str, Any]:
        response = await self._client.get(f"/api/tasks/{task_id}")
        response.raise_for_status()
        return response.json()

    async def wait_task(self, task_id: str, *, timeout: float = 300.0, poll: float = 2.0) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        start = loop.time()
        while loop.time() - start < timeout:
            task = await self.get_task(task_id)
            status = str(task.get("status", "")).upper()
            if status == "COMPLETED":
                return task
            if status in TERMINAL_FAILURES:
                detail = task.get("error") or (task.get("result") or {})
                raise KsGoError(f"task_{status.lower()}:{str(detail)[:300]}")
            await asyncio.sleep(poll)
        raise KsGoError("task_timeout")

    async def run_task(
        self,
        account_id: int,
        method: str,
        payload: dict[str, Any],
        *,
        deadline_secs: int = 90,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        created = await self.create_task(
            account_id,
            method,
            payload,
            deadline_secs=deadline_secs,
        )
        task_id = str(created.get("id") or "")
        if not task_id:
            raise KsGoError("task_id_missing")
        return await self.wait_task(task_id, timeout=timeout)

    @staticmethod
    def _normalize_history_messages(messages: list[Any]) -> list[dict[str, Any]]:
        """Flatten KS GO's {message: {...}, target_channel: {...}} envelopes."""
        normalized: list[dict[str, Any]] = []
        for item in messages:
            if not isinstance(item, dict):
                continue
            inner = item.get("message")
            if isinstance(inner, dict):
                message = dict(inner)
                if item.get("target_channel") is not None:
                    message["target_channel"] = item["target_channel"]
                normalized.append(message)
            else:
                normalized.append(item)
        return normalized

    async def get_chat_history_task(
        self,
        account_id: int,
        username: str,
        *,
        limit: int = 10,
    ) -> dict[str, Any]:
        task = await self.run_task(
            account_id,
            "getChatHistory",
            {"limit": limit, "target": {"domain": username.lstrip("@")}},
        )
        result = dict(task.get("result") or {})
        result["messages"] = self._normalize_history_messages(
            list(result.get("messages") or [])
        )
        task["result"] = result
        return task

    async def get_chat_history(
        self,
        account_id: int,
        username: str,
        *,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        task = await self.get_chat_history_task(account_id, username, limit=limit)
        result = task.get("result") or {}
        return list(result.get("messages") or [])

    async def resolve_channel(self, account_id: int, username: str) -> dict[str, Any] | None:
        """Resolve a username to a channel; returns None when it does not exist."""
        try:
            task = await self.run_task(
                account_id,
                "getFullChannel",
                {"target": {"domain": username.lstrip("@")}},
                deadline_secs=60,
                timeout=90,
            )
        except KsGoError:
            return None
        result = task.get("result") or {}
        channel = result.get("channel") or {}
        if not channel or channel.get("forbidden"):
            return None
        full_channel = result.get("full_channel") or {}
        if full_channel.get("linked_chat_id"):
            channel["linked_chat_id"] = int(full_channel["linked_chat_id"])
        raw = channel.get("raw") or {}
        if raw.get("access_hash") and not channel.get("access_hash"):
            channel["access_hash"] = raw["access_hash"]
        return channel

    async def read_history_task(
        self,
        account_id: int,
        username: str,
        max_id: int,
    ) -> dict[str, Any]:
        return await self.run_task(
            account_id,
            "readHistory",
            {"max_id": max_id, "target": {"domain": username.lstrip("@")}},
        )

    async def read_history(
        self,
        account_id: int,
        username: str,
        max_id: int,
    ) -> dict[str, Any]:
        task = await self.read_history_task(account_id, username, max_id)
        return task.get("result") or {}

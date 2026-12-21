"""Independent planner/writer model profiles and OpenAI-compatible clients."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from ks_core.schema.warmup import ModelAssignment, ModelProfile, ModelRole


@dataclass(frozen=True)
class WritingRequest:
    request_id: str
    goal: str
    context_hash: str
    snapshot: dict[str, Any]
    style: str


class WarmupWriter(Protocol):
    async def write(self, request: WritingRequest) -> str | None: ...


class WarmupPlanner(Protocol):
    async def choose_goal(self, *, snapshot: dict[str, Any], allowed_goals: list[str]) -> str | None: ...


class WarmupModelSettings(BaseSettings):
    planner_api_base_url: str = "https://api.deepseek.com"
    planner_api_key: SecretStr | None = None
    planner_model: str = "deepseek-chat"
    planner_timeout_seconds: int = 20
    planner_temperature: float = 0.2
    planner_prompt_version: str = "planner-v1"
    planner_schema_version: str = "planner-schema-v1"

    writer_api_base_url: str = "https://api.deepseek.com"
    writer_api_key: SecretStr | None = None
    writer_model: str = "deepseek-chat"
    writer_timeout_seconds: int = 12
    writer_temperature: float = 0.8
    writer_prompt_version: str = "writer-v1"
    writer_schema_version: str = "writer-schema-v1"

    fallback_api_base_url: str | None = None
    fallback_api_key: SecretStr | None = None
    fallback_model: str = "deepseek-chat"
    fallback_timeout_seconds: int = 20

    model_config = SettingsConfigDict(env_prefix="WARMUP_", env_file=".env", extra="ignore")


def model_assignment_from_env(settings: WarmupModelSettings) -> ModelAssignment:
    return ModelAssignment(
        planner=ModelProfile(
            profile_id="warmup-planner-v1",
            role=ModelRole.PLANNER,
            provider="openai-compatible",
            model=settings.planner_model,
            options={"temperature": settings.planner_temperature},
            prompt_version=settings.planner_prompt_version,
            schema_version=settings.planner_schema_version,
            timeout_seconds=settings.planner_timeout_seconds,
            fallback_profile_id="fallback-openai-compatible" if settings.fallback_api_base_url else None,
        ),
        writer=ModelProfile(
            profile_id="warmup-writer-v1",
            role=ModelRole.WRITER,
            provider="openai-compatible",
            model=settings.writer_model,
            options={"temperature": settings.writer_temperature},
            prompt_version=settings.writer_prompt_version,
            schema_version=settings.writer_schema_version,
            timeout_seconds=settings.writer_timeout_seconds,
            fallback_profile_id="fallback-openai-compatible" if settings.fallback_api_base_url else None,
        ),
    )


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        profile: ModelProfile,
        base_url: str,
        api_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        fallback_profile: ModelProfile | None = None,
        fallback_base_url: str | None = None,
        fallback_api_key: str | None = None,
    ) -> None:
        self._profile = profile
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._transport = transport
        self._fallback_profile = fallback_profile
        self._fallback_base_url = fallback_base_url.rstrip("/") if fallback_base_url else None
        self._fallback_api_key = fallback_api_key

    async def complete(self, *, messages: list[dict[str, str]], tools: list[dict] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self._profile.model,
            "messages": messages,
            **self._profile.options,
        }
        if tools is not None:
            body["tools"] = tools
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                timeout=self._profile.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post("/chat/completions", json=body)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError:
            if not self._fallback_profile or not self._fallback_base_url or not self._fallback_api_key:
                raise
            fallback_body = {**body, "model": self._fallback_profile.model}
            async with httpx.AsyncClient(
                base_url=self._fallback_base_url,
                headers={"Authorization": f"Bearer {self._fallback_api_key}", "Content-Type": "application/json"},
                timeout=self._fallback_profile.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post("/chat/completions", json=fallback_body)
            response.raise_for_status()
            return response.json()


class OpenAIPlanner:
    def __init__(
        self,
        *,
        profile: ModelProfile,
        base_url: str,
        api_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        fallback_profile: ModelProfile | None = None,
        fallback_base_url: str | None = None,
        fallback_api_key: str | None = None,
    ) -> None:
        self._client = OpenAICompatibleClient(
            profile=profile,
            base_url=base_url,
            api_key=api_key,
            transport=transport,
            fallback_profile=fallback_profile,
            fallback_base_url=fallback_base_url,
            fallback_api_key=fallback_api_key,
        )

    async def choose_goal(self, *, snapshot: dict[str, Any], allowed_goals: list[str]) -> str | None:
        if not allowed_goals:
            return None
        messages = [
            {"role": "system", "content": 'Choose one goal from the whitelist or noop. Return JSON {"goal":"..."}.'},
            {
                "role": "user",
                "content": json.dumps({"snapshot": snapshot, "allowed_goals": allowed_goals}, ensure_ascii=False),
            },
        ]
        result = await self._client.complete(messages=messages, tools=_read_only_tools())
        try:
            content = result["choices"][0]["message"]["content"]
            goal = json.loads(content).get("goal")
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            return None
        return goal if goal in allowed_goals else None


class OpenAIWriter:
    def __init__(
        self,
        *,
        profile: ModelProfile,
        base_url: str,
        api_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        fallback_profile: ModelProfile | None = None,
        fallback_base_url: str | None = None,
        fallback_api_key: str | None = None,
    ) -> None:
        self._client = OpenAICompatibleClient(
            profile=profile,
            base_url=base_url,
            api_key=api_key,
            transport=transport,
            fallback_profile=fallback_profile,
            fallback_base_url=fallback_base_url,
            fallback_api_key=fallback_api_key,
        )

    async def write(self, request: WritingRequest) -> str | None:
        if request.goal == "comment_on_post":
            system_content = (
                "Write one very short casual reaction in the target language to the supplied post. "
                "Return exactly 1-2 lowercase words, no punctuation, no emoji, no explanation. "
                "It must sound like a real user's quick reaction, not a summary, compliment or fact. "
                "Examples: огонь, супер, круто, прикольно, интересно, согласен, да, вкусно, поздравляю, жесть; "
                "nice, cool, wow. "
                "No advertising, links, personal claims, questions or invented experience. "
                "Return ABSTAIN if no natural short reaction is possible."
            )
        else:
            system_content = (
                "Write one short human message in the target language, grounded only in the supplied context. "
                "No advertising, links, personal claims, follow-up questions or invented experience. "
                "Return ABSTAIN when the context is insufficient."
            )
        messages = [
            {
                "role": "system",
                "content": system_content,
            },
            {
                "role": "user",
                "content": json.dumps(
                    {"goal": request.goal, "style": request.style, "context": request.snapshot}, ensure_ascii=False
                ),
            },
        ]
        result = await self._client.complete(messages=messages, tools=None)
        try:
            text = result["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError):
            return None
        if not text or text.upper() == "ABSTAIN":
            return None
        return text


def _read_only_tools() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": "read_context",
                "description": "Read the already supplied immutable context snapshot. Never sends or mutates anything.",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        }
    ]


class NullWriter:
    async def write(self, request: WritingRequest) -> str | None:
        return None

"""OpenAI-compatible model fallback without changing action semantics."""

from __future__ import annotations

import httpx
import pytest

from ks_core.schema.warmup import ModelRole
from ks_core.warmup.models import OpenAICompatibleClient, WarmupModelSettings, model_assignment_from_env


def _profile(role=ModelRole.PLANNER):
    from ks_core.schema.warmup import ModelProfile

    return ModelProfile(
        profile_id=f"{role.value}-primary",
        role=role,
        provider="deepseek-official",
        model="deepseek-chat",
        options={"temperature": 0.2},
        prompt_version="primary-v1",
        schema_version="primary-schema-v1",
        timeout_seconds=1,
    )


@pytest.mark.asyncio
async def test_primary_deepseek_failure_uses_fallback_provider() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if str(request.url).startswith("https://api.deepseek.com"):
            return httpx.Response(503, json={"error": "temporary"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = OpenAICompatibleClient(
        profile=_profile(),
        base_url="https://api.deepseek.com",
        api_key="primary-key",
        fallback_profile=_profile(),
        fallback_base_url="https://fallback.example.com",
        fallback_api_key="fallback-key",
        transport=httpx.MockTransport(handler),
    )
    result = await client.complete(messages=[{"role": "user", "content": "test"}])
    assert result["choices"][0]["message"]["content"] == "ok"
    assert calls == [
        "https://api.deepseek.com/chat/completions",
        "https://fallback.example.com/chat/completions",
    ]


def test_fallback_profile_is_recorded_independently() -> None:
    settings = WarmupModelSettings(
        fallback_api_base_url="https://fallback.example.com",
        fallback_api_key="fallback-key",
    )
    assignment = model_assignment_from_env(settings)
    assert assignment.planner.fallback_profile_id == "fallback-openai-compatible"
    assert assignment.writer.fallback_profile_id == "fallback-openai-compatible"

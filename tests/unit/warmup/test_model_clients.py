import json

import httpx
import pytest

from ks_core.warmup.models import (
    OpenAIPlanner,
    OpenAIWriter,
    WarmupModelSettings,
    WritingRequest,
    model_assignment_from_env,
)


@pytest.mark.asyncio
async def test_planner_and_writer_use_independent_profiles_and_tools() -> None:
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append((str(request.url), payload))
        if payload["model"] == "planner-model":
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"goal":"read_updates"}'}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Короткий комментарий"}}]})

    planner = OpenAIPlanner(
        profile=model_assignment_from_env(WarmupModelSettings()).planner,
        base_url="http://planner.test",
        api_key="planner-key",
        transport=httpx.MockTransport(handler),
    )
    writer = OpenAIWriter(
        profile=model_assignment_from_env(WarmupModelSettings()).writer,
        base_url="http://writer.test",
        api_key="writer-key",
        transport=httpx.MockTransport(handler),
    )
    settings = WarmupModelSettings(
        planner_model="planner-model",
        writer_model="writer-model",
        planner_api_base_url="http://planner.test",
        writer_api_base_url="http://writer.test",
    )
    assignment = model_assignment_from_env(settings)
    planner._client._profile = assignment.planner
    writer._client._profile = assignment.writer

    goal = await planner.choose_goal(snapshot={"post_id": 1}, allowed_goals=["read_updates", "rest"])
    text = await writer.write(WritingRequest(request_id="w1", goal="comment", context_hash="hash", snapshot={"post_id": 1}, style="plain"))

    assert goal == "read_updates"
    assert text == "Короткий комментарий"
    planner_body = next(body for _, body in requests if body["model"] == "planner-model")
    writer_body = next(body for _, body in requests if body["model"] == "writer-model")
    assert planner_body["tools"][0]["function"]["name"] == "read_context"
    assert "tools" not in writer_body
    assert planner_body["temperature"] != writer_body["temperature"]


@pytest.mark.asyncio
async def test_writer_abstain_prevents_public_text() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "ABSTAIN"}}]})

    writer = OpenAIWriter(
        profile=model_assignment_from_env(WarmupModelSettings()).writer,
        base_url="http://writer.test",
        api_key="writer-key",
        transport=httpx.MockTransport(handler),
    )

    assert await writer.write(WritingRequest(request_id="w2", goal="comment", context_hash="hash", snapshot={}, style="plain")) is None


@pytest.mark.asyncio
async def test_writer_comment_on_post_uses_short_reaction_prompt() -> None:
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen.append(payload)
        return httpx.Response(200, json={"choices": [{"message": {"content": "огонь"}}]})

    writer = OpenAIWriter(
        profile=model_assignment_from_env(WarmupModelSettings()).writer,
        base_url="http://writer.test",
        api_key="writer-key",
        transport=httpx.MockTransport(handler),
    )
    text = await writer.write(
        WritingRequest(
            request_id="short-1",
            goal="comment_on_post",
            context_hash="hash",
            snapshot={"text": "Пост про новый релиз"},
            style="plain",
        )
    )
    assert text == "огонь"
    system_prompt = seen[0]["messages"][0]["content"]
    assert "1-2 lowercase words" in system_prompt
    assert "no punctuation" in system_prompt

"""Offline checks for the SearXNG-backed search path."""

from __future__ import annotations

import pytest

from search_agent import SearchAgent


def test_username_extraction_accepts_channels_and_rejects_invites() -> None:
    assert SearchAgent._username_from_url("https://t.me/pythonlib") == "pythonlib"
    assert SearchAgent._username_from_url("https://t.me/s/habr_com?before=10") == "habr_com"
    assert SearchAgent._username_from_url("https://t.me/joinchat/ABC123") is None
    assert SearchAgent._username_from_url("https://t.me/+EPJfLFi7gVxkMTli") is None
    assert SearchAgent._username_from_url("https://example.com/abc") is None


@pytest.mark.asyncio
async def test_searxng_extraction_dedupes_and_filters(monkeypatch) -> None:
    agent = SearchAgent()
    monkeypatch.setattr(agent, "searxng_url", "http://127.0.0.1:8888")

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "results": [
                    {"url": "https://t.me/pythonlib", "title": "Python", "content": "python chat"},
                    {"url": "https://t.me/pythonlib", "title": "dup", "content": ""},
                    {"url": "https://t.me/joinchat/ABC", "title": "invite", "content": ""},
                    {"url": "https://t.me/habr_com", "title": "Habr", "content": "it"},
                ]
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return None

        async def get(self, *_args, **_kwargs):
            return FakeResponse()

    def fake_client(*_args, **_kwargs):
        return FakeClient()

    import search_agent as module

    monkeypatch.setattr(module.httpx, "AsyncClient", fake_client)

    channels = await agent._search_searxng(["python chat"])

    assert set(channels) == {"pythonlib", "habr_com"}
    assert channels["pythonlib"]["username"] == "@pythonlib"

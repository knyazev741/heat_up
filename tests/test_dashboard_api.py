"""Offline checks for the domain-only dashboard API and session auth."""

from __future__ import annotations

from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

import database
from dashboard.app import init_dashboard
from dashboard.auth import hash_password
from dashboard.session import create_session, valid_session


def _client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setattr(database, "DATABASE_PATH", str(tmp_path / "sessions.db"))
    database.init_database()
    monkeypatch.setenv("DASHBOARD_SECRET", "test-secret")
    monkeypatch.setenv("DASHBOARD_PASSWORD_HASH", hash_password("testpass"))
    app = FastAPI()
    init_dashboard(app)
    return TestClient(app)


def test_auth_required_and_login_flow(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    assert client.get("/dashboard/api/overview").status_code == 401
    assert client.post("/dashboard/api/login", json={"password": "wrong"}).status_code == 401
    response = client.post("/dashboard/api/login", json={"password": "testpass"})
    assert response.status_code == 200
    assert client.get("/dashboard/api/session").json() == {"authenticated": True}
    assert client.get("/dashboard/api/overview").status_code == 200
    assert client.get("/dashboard/").status_code == 200
    assert client.post("/dashboard/api/logout").status_code == 200
    assert client.get("/dashboard/api/overview").status_code == 401


def test_overview_accounts_settings_and_static_ui(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setattr("dashboard.api.settings.warmup_pilot_account_ids", "212,216")
    with database.get_db_connection() as conn:
        conn.execute(
            "INSERT INTO accounts (id, session_id, phone_number, account_type) VALUES (212, '9150', 'test', 'warmup')"
        )
    client.post("/dashboard/api/login", json={"password": "testpass"})
    overview = client.get("/dashboard/api/overview").json()
    assert overview["programs"] == 0
    accounts = client.get("/dashboard/api/accounts").json()
    assert accounts[0]["id"] == 212
    assert accounts[0]["allowlisted"] is True
    assert accounts[0]["reads_24h"] == 0
    assert accounts[0]["joins_24h"] == 0
    assert accounts[0]["noop_24h"] == 0
    assert accounts[0]["joined_targets"] == 0
    settings = client.get("/dashboard/api/settings").json()
    assert settings["planner_model"] == "deepseek-chat"
    assert settings["deepseek_key_present"] in {True, False}
    html = client.get("/dashboard/").text
    assert "data-ui" in html
    assert "Domain control" in html
    assert "overview-title" in html


def test_search_uses_real_agent_contract(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    mock = AsyncMock(return_value=[{"chat_username": "@python", "chat_type": "channel", "relevance_score": 0.8}])
    monkeypatch.setattr("dashboard.api.SearchAgent.find_relevant_chats", mock)
    client.post("/dashboard/api/login", json={"password": "testpass"})
    response = client.post("/dashboard/api/search", json={"interests": ["python programming"], "limit": 1})
    assert response.status_code == 200
    assert response.json()["results"][0]["chat_username"] == "@python"
    mock.assert_awaited_once()


def test_signed_session_validation() -> None:
    token = create_session()
    assert valid_session(token)
    assert not valid_session(token + "x")
    assert not valid_session("garbage")

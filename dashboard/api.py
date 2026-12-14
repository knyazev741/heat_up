"""API for the new, domain-only Heat Up dashboard."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from cohort_analysis import WarmupCohortAnalyzer
from config import settings
from dashboard.session import COOKIE_NAME, authenticate, valid_session
from database import get_db_connection
from safety_switch import get_warmup_actions_switch_state, set_warmup_actions_paused
from search_agent import SearchAgent
from warmup_runtime import FullWarmupRuntime

router = APIRouter(prefix="/dashboard/api")


def require_dashboard_auth(request: Request) -> None:
    if not valid_session(request.cookies.get(COOKIE_NAME)):
        raise HTTPException(status_code=401, detail="Dashboard authentication required")


@router.post("/login")
async def login(payload: dict[str, Any], response: Response) -> dict[str, bool]:
    token = authenticate(str(payload.get("password", "")))
    if token is None:
        raise HTTPException(status_code=401, detail="Invalid dashboard password")
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=8 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/",
    )
    return {"ok": True}


@router.post("/logout", dependencies=[Depends(require_dashboard_auth)])
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/session", dependencies=[Depends(require_dashboard_auth)])
async def session_status() -> dict[str, bool]:
    return {"authenticated": True}


@router.get("/overview", dependencies=[Depends(require_dashboard_auth)])
async def overview() -> dict[str, Any]:
    with get_db_connection() as conn:
        programs = conn.execute("SELECT COUNT(*) FROM warmup_program_records").fetchone()[0]
        attached = conn.execute("SELECT COUNT(*) FROM warmup_program_records WHERE work_mode != 'no_work'").fetchone()[0]
        episodes = conn.execute("SELECT state, COUNT(*) AS count FROM warmup_episode_records GROUP BY state").fetchall()
        unknown = conn.execute("SELECT COUNT(*) FROM warmup_action_records WHERE outcome = 'unknown'").fetchone()[0]
        handoffs = conn.execute("SELECT COUNT(*) FROM warmup_handoffs WHERE state IN ('attaching', 'draining')").fetchone()[0]
        accounts = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        targets = conn.execute("SELECT COUNT(*) FROM warmup_targets").fetchone()[0]
    return {
        "programs": programs,
        "attached": attached,
        "episodes": {row["state"]: row["count"] for row in episodes},
        "unknown": unknown,
        "handoffs_open": handoffs,
        "accounts": accounts,
        "targets": targets,
        "full_logic_enabled": settings.warmup_full_logic_enabled,
        "scheduler_enabled": settings.scheduler_enabled,
        "warmup_actions_switch": get_warmup_actions_switch_state(),
    }


def _pilot_ids() -> set[int]:
    return {
        int(value)
        for value in settings.warmup_pilot_account_ids.replace(",", " ").split()
        if value.strip()
    }


@router.get("/accounts", dependencies=[Depends(require_dashboard_auth)])
async def accounts() -> list[dict[str, Any]]:
    pilot = _pilot_ids()
    with get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT a.id, a.session_id, a.warmup_stage, a.is_active, a.is_frozen,
                   a.is_banned, a.is_deleted, a.last_warmup_date,
                   p.work_mode, p.work_fence, p.data
            FROM accounts a
            LEFT JOIN warmup_program_records p ON p.account_id = a.id
            ORDER BY a.id DESC LIMIT 250
            """
        ).fetchall()
        cutoff = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
        action_rows = conn.execute(
            """
            SELECT account_id, outcome, updated_at,
                   json_extract(data, '$.action_class') AS action_class
            FROM warmup_action_records WHERE updated_at >= ?
            """,
            (cutoff,),
        ).fetchall()
        noop_rows = conn.execute(
            """
            SELECT account_id, COUNT(*) AS count FROM warmup_episode_records
            WHERE state = 'noop' AND updated_at >= ? GROUP BY account_id
            """,
            (cutoff,),
        ).fetchall()
        joined_rows = conn.execute(
            """
            SELECT account_id, COUNT(*) AS count FROM warmup_targets
            WHERE membership = 'joined' AND status != 'REJECTED' GROUP BY account_id
            """
        ).fetchall()
    metrics: dict[int, dict[str, Any]] = {}
    for action in action_rows:
        account_metrics = metrics.setdefault(
            action["account_id"],
            {"reads_24h": 0, "joins_24h": 0, "last_action_at": None, "last_outcome": None},
        )
        if action["outcome"] not in {"succeeded", "reconciled_success"}:
            continue
        if action["action_class"] in {"bg_read", "bg_read_mark"}:
            account_metrics["reads_24h"] += 1
        elif action["action_class"] == "bg_join":
            account_metrics["joins_24h"] += 1
        previous = account_metrics["last_action_at"]
        if previous is None or action["updated_at"] > previous:
            account_metrics["last_action_at"] = action["updated_at"]
            account_metrics["last_outcome"] = action["outcome"]
    noop_counts = {row["account_id"]: row["count"] for row in noop_rows}
    joined_counts = {row["account_id"]: row["count"] for row in joined_rows}
    result = []
    for row in rows:
        program = json.loads(row["data"]) if row["data"] else {}
        result.append(
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "warmup_stage": row["warmup_stage"],
                "active": bool(row["is_active"]),
                "frozen": bool(row["is_frozen"]),
                "banned": bool(row["is_banned"]),
                "deleted": bool(row["is_deleted"]),
                "last_warmup_date": row["last_warmup_date"],
                "work_mode": row["work_mode"] or "no_work",
                "work_fence": row["work_fence"] or 0,
                "health": program.get("health"),
                "program_state": program.get("state"),
                "unknown_open": program.get("unknown_open", False),
                "allowlisted": row["id"] in pilot,
                **metrics.get(
                    row["id"],
                    {"reads_24h": 0, "joins_24h": 0, "last_action_at": None, "last_outcome": None},
                ),
                "noop_24h": noop_counts.get(row["id"], 0),
                "joined_targets": joined_counts.get(row["id"], 0),
            }
        )
    return result


@router.get("/accounts/{account_id}", dependencies=[Depends(require_dashboard_auth)])
async def account_detail(account_id: int) -> dict[str, Any]:
    with get_db_connection() as conn:
        account = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if account is None:
            raise HTTPException(status_code=404, detail="Account not found")
        program = conn.execute("SELECT data FROM warmup_program_records WHERE account_id = ?", (account_id,)).fetchone()
        targets = conn.execute("SELECT * FROM warmup_targets WHERE account_id = ? ORDER BY id", (account_id,)).fetchall()
        episodes = conn.execute(
            "SELECT id, episode_uuid, state, planned_start, planned_end, data FROM warmup_episode_records WHERE account_id = ? ORDER BY id DESC LIMIT 30",
            (account_id,),
        ).fetchall()
        actions = conn.execute(
            "SELECT request_id, state, outcome, data FROM warmup_action_records WHERE account_id = ? ORDER BY updated_at DESC LIMIT 30",
            (account_id,),
        ).fetchall()
    return {
        "account": {key: account[key] for key in ("id", "session_id", "warmup_stage", "is_active", "is_frozen", "is_banned", "is_deleted", "last_warmup_date")},
        "program": json.loads(program["data"]) if program else None,
        "targets": [_target(row) for row in targets],
        "episodes": [_episode(row) for row in episodes],
        "actions": [_action(row) for row in actions],
    }


def _target(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "account_id": row["account_id"],
        "username": row["username"],
        "peer_type": row["peer_type"],
        "status": row["status"],
        "language": row["language"],
        "topics": json.loads(row["topics"]),
        "discussion_allowed": bool(row["discussion_allowed"]),
        "membership": row["membership"],
    }


def _episode(row) -> dict[str, Any]:
    data = json.loads(row["data"])
    return {
        "id": row["id"],
        "episode_uuid": row["episode_uuid"],
        "state": row["state"],
        "goal": data.get("goal"),
        "reason": data.get("reason"),
        "origin": data.get("origin"),
        "work_fence": data.get("work_fence"),
        "planned_start": row["planned_start"],
        "planned_end": row["planned_end"],
    }


def _action(row) -> dict[str, Any]:
    data = json.loads(row["data"])
    return {
        "request_id": row["request_id"],
        "state": row["state"],
        "outcome": row["outcome"],
        "action_class": data.get("action_class"),
        "semantic_dedup_key": data.get("semantic_dedup_key"),
        "context_hash": data.get("context_hash"),
        "ks_go_task_uuid": data.get("ks_go_task_uuid"),
        "task_error": data.get("task_error"),
    }


@router.get("/targets", dependencies=[Depends(require_dashboard_auth)])
async def targets(account_id: int | None = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM warmup_targets"
    args: tuple = ()
    if account_id is not None:
        query += " WHERE account_id = ?"
        args = (account_id,)
    query += " ORDER BY status, id LIMIT 300"
    with get_db_connection() as conn:
        rows = conn.execute(query, args).fetchall()
    return [_target(row) for row in rows]


@router.get("/episodes", dependencies=[Depends(require_dashboard_auth)])
async def episodes(account_id: int | None = None) -> list[dict[str, Any]]:
    query = "SELECT id, episode_uuid, state, planned_start, planned_end, data FROM warmup_episode_records"
    args: tuple = ()
    if account_id is not None:
        query += " WHERE account_id = ?"
        args = (account_id,)
    query += " ORDER BY id DESC LIMIT 100"
    with get_db_connection() as conn:
        rows = conn.execute(query, args).fetchall()
    return [_episode(row) for row in rows]


@router.get("/actions", dependencies=[Depends(require_dashboard_auth)])
async def actions(account_id: int | None = None) -> list[dict[str, Any]]:
    query = "SELECT request_id, state, outcome, data FROM warmup_action_records"
    args: tuple = ()
    if account_id is not None:
        query += " WHERE account_id = ?"
        args = (account_id,)
    query += " ORDER BY updated_at DESC LIMIT 100"
    with get_db_connection() as conn:
        rows = conn.execute(query, args).fetchall()
    return [_action(row) for row in rows]


@router.get("/cohort", dependencies=[Depends(require_dashboard_auth)])
async def cohort() -> dict[str, Any]:
    return await WarmupCohortAnalyzer().report()


@router.get("/settings", dependencies=[Depends(require_dashboard_auth)])
async def dashboard_settings() -> dict[str, Any]:
    return {
        "scheduler_enabled": settings.scheduler_enabled,
        "full_logic_enabled": settings.warmup_full_logic_enabled,
        "passive_enabled": settings.warmup_passive_enabled,
        "community_enabled": settings.warmup_community_enabled,
        "passive_shared_enabled": settings.warmup_passive_shared_enabled,
        "readiness_enforce": settings.warmup_readiness_enforce,
        "order_coexistence": settings.warmup_order_coexistence,
        "pilot_account_ids": sorted(_pilot_ids()),
        "planner_model": settings.warmup_planner_model,
        "writer_model": settings.warmup_writer_model,
        "deepseek_key_present": bool(settings.deepseek_api_key),
        "fallback_configured": bool(__import__("os").getenv("WARMUP_FALLBACK_API_BASE_URL") and __import__("os").getenv("WARMUP_FALLBACK_API_KEY")),
        "dashboard_password_hash_configured": bool(__import__("os").getenv("DASHBOARD_PASSWORD_HASH")),
        "api_key_command": "read -s -p 'DeepSeek API key: ' DS_KEY; python3 scripts/set_deepseek_key.py \"$DS_KEY\"",
    }


@router.post("/warmup-now", dependencies=[Depends(require_dashboard_auth)])
async def warmup_now(payload: dict[str, Any]) -> dict[str, Any]:
    from main import warmup_scheduler

    account_id = int(payload["account_id"])
    if not warmup_scheduler._is_pilot_account(account_id):
        raise HTTPException(status_code=403, detail="Account is not in warmup pilot allowlist")
    asyncio.create_task(warmup_scheduler.warmup_account(account_id))
    return {"started": True, "account_id": account_id}


@router.post("/work/attach", dependencies=[Depends(require_dashboard_auth)])
async def attach_work(payload: dict[str, Any]) -> dict[str, Any]:
    from ks_core.schema.warmup import WorkMode

    if not settings.warmup_full_logic_enabled:
        raise HTTPException(status_code=503, detail="Full warmup logic is disabled")
    mode = WorkMode(payload.get("work_mode", settings.warmup_order_coexistence))
    if mode == WorkMode.PASSIVE_SHARED and not settings.warmup_passive_shared_enabled:
        raise HTTPException(status_code=409, detail="PASSIVE_SHARED is disabled")
    runtime = FullWarmupRuntime()
    account_id = int(payload["account_id"])
    work_id = int(payload["work_id"])
    program = await runtime.attach_work(account_id=account_id, work_id=work_id, work_mode=mode)
    return {"account_id": account_id, "work_id": work_id, "state": program.state.value}


@router.post("/pause", dependencies=[Depends(require_dashboard_auth)])
async def pause(payload: dict[str, Any]) -> dict[str, Any]:
    paused = bool(payload.get("paused", True))
    state = set_warmup_actions_paused(paused, str(payload.get("reason", "dashboard")))
    return state


@router.post("/search", dependencies=[Depends(require_dashboard_auth)])
async def search(payload: dict[str, Any]) -> dict[str, Any]:
    interests = [str(value).strip() for value in payload.get("interests", []) if str(value).strip()]
    if not interests or len(interests) > 3:
        raise HTTPException(status_code=400, detail="Provide one to three interests")
    limit = max(1, min(5, int(payload.get("limit", 3))))
    account_id = payload.get("account_id")
    if account_id is not None:
        account_id = int(account_id)
    persona = {"generated_name": "Dashboard researcher", "interests": interests}
    results = await SearchAgent().find_relevant_chats(persona, limit=limit, account_id=account_id)
    return {"count": len(results), "results": results}

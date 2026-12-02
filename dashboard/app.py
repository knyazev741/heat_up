"""Domain-only Heat Up dashboard: static UI plus its own API, no legacy NiceGUI pages."""

from __future__ import annotations

from pathlib import Path

from fastapi.staticfiles import StaticFiles

from dashboard.api import router


def init_dashboard(fastapi_app, storage_secret: str | None = None):
    """Mount only the new warmup domain dashboard and its API."""
    fastapi_app.include_router(router)
    static_dir = Path(__file__).resolve().parent / "static"
    fastapi_app.mount("/dashboard", StaticFiles(directory=str(static_dir), html=True), name="warmup-dashboard")
    print("Domain dashboard initialized at /dashboard/")

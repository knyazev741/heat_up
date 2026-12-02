"""Signed, HttpOnly dashboard session cookies independent of legacy NiceGUI."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from dashboard.auth import verify_password

COOKIE_NAME = "heat_up_session"
SESSION_TTL_SECONDS = 8 * 60 * 60


def _secret() -> bytes:
    return os.getenv("DASHBOARD_SECRET", "heat_up_dashboard_secret_change_me").encode()


def _sign(payload: bytes) -> str:
    return hmac.new(_secret(), payload, hashlib.sha256).hexdigest()


def create_session() -> str:
    payload = json.dumps({"exp": int(time.time()) + SESSION_TTL_SECONDS}, separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    return f"{encoded}.{_sign(encoded.encode())}"


def valid_session(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    encoded, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _sign(encoded.encode())):
        return False
    try:
        padding = "=" * (-len(encoded) % 4)
        payload: dict[str, Any] = json.loads(base64.urlsafe_b64decode(encoded + padding))
        return int(payload["exp"]) > int(time.time())
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return False


def authenticate(password: str) -> str | None:
    return create_session() if verify_password(password) else None

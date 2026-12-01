"""Warmup application-level errors."""

from __future__ import annotations

from typing import Any

from ks_api.application.errors import UseCaseError


class WarmupUseCaseError(UseCaseError):
    error_code = "error.warmup.usecase"

    def __init__(self, reason_code: str, **context: Any) -> None:
        self.reason_code = reason_code
        super().__init__(detail={"reason": reason_code, **context})

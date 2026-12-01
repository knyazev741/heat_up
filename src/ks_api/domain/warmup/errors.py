"""Machine-readable warmup domain errors."""

from __future__ import annotations

from typing import Any

from ks_api.errors import AppError


class WarmupError(AppError):
    def __init__(self, reason_code: str, **context: Any) -> None:
        self.reason_code = reason_code
        super().__init__(detail={"reason": reason_code, **context})


class WarmupReadinessError(WarmupError):
    error_code = "error.warmup.readiness"


class WarmupTransitionError(WarmupError):
    error_code = "error.warmup.transition"


class WarmupCapabilityError(WarmupError):
    error_code = "error.warmup.capability"


class WarmupProgramNotFoundError(WarmupError):
    error_code = "error.warmup.program_not_found"


class WarmupConcurrencyError(WarmupError):
    error_code = "error.warmup.concurrency"


class WarmupDuplicateError(WarmupError):
    error_code = "error.warmup.duplicate"

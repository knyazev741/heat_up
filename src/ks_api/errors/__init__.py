"""Base application error hierarchy.

All application errors (service, use-cases, transport) inherit from AppError.
The global exception handler catches AppError and maps to HTTP status codes.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base for all application errors.

    Attributes:
        error_code: Unique identifier used as i18n translation key.
        detail: Additional context data included in error response.
    """

    error_code: str = "error.internal"

    def __init__(
        self,
        detail: dict[str, Any] | None = None,
        *,
        error_code: str | None = None,
    ) -> None:
        self.detail = detail or {}
        if error_code is not None:
            self.error_code = error_code
        super().__init__(self.error_code)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(error_code={self.error_code!r}, detail={self.detail!r})"

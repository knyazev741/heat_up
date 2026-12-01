"""Base use-case errors without unrelated domain imports."""

from ks_api.errors import AppError


class UseCaseError(AppError):
    """Base for application-level orchestration errors."""


__all__ = ["UseCaseError"]

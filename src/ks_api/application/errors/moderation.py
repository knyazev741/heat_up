"""Moderation application error definitions."""

from __future__ import annotations

from ks_api.application.errors.base import UseCaseError
from ks_api.domain.moderation.errors import (
    ModerationUnknownRequestTypeError as ModerationUnknownRequestTypeError,  # noqa: PLC0414
)


class ModerationRequestAlreadyClosedError(UseCaseError):
    error_code = "error.moderation.request_already_closed"

    def __init__(self, request_id: int) -> None:
        super().__init__(detail={"request_id": request_id})


class ModerationRequestForbiddenError(UseCaseError):
    """The caller may not create a moderation request for the target order."""

    error_code = "error.moderation.forbidden"

    def __init__(self, order_id: int | None = None) -> None:
        super().__init__(detail={"order_id": order_id})


class StrapiApiError(UseCaseError):
    error_code = "error.moderation.strapi_api_error"

    def __init__(self, message: str | None = None) -> None:
        detail: dict[str, object] = {}
        if message is not None:
            detail["message"] = message
        super().__init__(detail=detail)

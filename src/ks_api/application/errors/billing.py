"""Billing application error definitions."""

from __future__ import annotations

from ks_api.application.errors.base import UseCaseError
from ks_api.domain.billing.errors import (
    InvalidNotificationTerminalKeyError as InvalidNotificationTerminalKeyError,  # noqa: PLC0414
)
from ks_api.domain.billing.errors import InvalidNotificationTokenError as InvalidNotificationTokenError  # noqa: PLC0414


class TinkoffApiError(UseCaseError):
    error_code = "error.billing.tinkoff_api_error"

    def __init__(self, message: str | None = None) -> None:
        detail: dict[str, object] = {}
        if message is not None:
            detail["message"] = message
        super().__init__(detail=detail)


class InvoiceCreationError(UseCaseError):
    error_code = "error.billing.invoice_creation_failed"

    def __init__(self, message: str | None = None) -> None:
        detail: dict[str, object] = {}
        if message is not None:
            detail["message"] = message
        super().__init__(detail=detail)


class InvoicePaymentsDisabledError(UseCaseError):
    error_code = "error.billing.payments_disabled"

    def __init__(self, invoice_id: str | None = None) -> None:
        detail: dict[str, object] = {}
        if invoice_id is not None:
            detail["invoice_id"] = invoice_id
        super().__init__(detail=detail)


class InvoiceCorruptedPaymentIdError(UseCaseError):
    error_code = "error.billing.corrupted_payment_id"

    def __init__(self, invoice_id: str | None = None) -> None:
        detail: dict[str, object] = {}
        if invoice_id is not None:
            detail["invoice_id"] = invoice_id
        super().__init__(detail=detail)


class InvoiceMissingUserError(UseCaseError):
    error_code = "error.billing.invoice_missing_user"

    def __init__(self, invoice_id: str | None = None) -> None:
        detail: dict[str, object] = {}
        if invoice_id is not None:
            detail["invoice_id"] = invoice_id
        super().__init__(detail=detail)


class InvoiceUserNotFoundError(UseCaseError):
    error_code = "error.billing.invoice_user_not_found"

    def __init__(self, user_id: int | None = None) -> None:
        detail: dict[str, object] = {}
        if user_id is not None:
            detail["user_id"] = user_id
        super().__init__(detail=detail)

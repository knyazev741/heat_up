"""Base use case error class.

All use case-specific errors inherit from UseCaseError.
The error_code field is used as the i18n translation key.
"""

from ks_api.errors import AppError


class UseCaseError(AppError):
    """Base for all use-case-level orchestration errors.

    Subclasses define error_code used as i18n translation key.
    The existing exception handler translates error_code -> localized message.
    """

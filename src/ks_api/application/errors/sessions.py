from __future__ import annotations

from ks_api.application.errors.base import UseCaseError


class SessionInvalidStatusError(UseCaseError):
    error_code = "error.sessions.invalid_status"

    def __init__(self, current_status: str, required_status: str | None = None) -> None:
        detail: dict = {"current_status": current_status}
        if required_status is not None:
            detail["required_status"] = required_status
        super().__init__(detail=detail)


class SessionImportError(UseCaseError):
    error_code = "error.sessions.import_failed"


class SessionRevisionError(UseCaseError):
    error_code = "error.sessions.revision_failed"


class SessionRevisionNotFound(UseCaseError):
    error_code = "error.sessions.revision_not_found"


class SessionArchiveDispatchError(UseCaseError):
    error_code = "error.sessions.archive_dispatch_failed"

    def __init__(self, message: str | None = None) -> None:
        detail: dict[str, object] = {}
        if message is not None:
            detail["message"] = message
        super().__init__(detail=detail)


class SessionNotEligibleForKsGoLoginError(UseCaseError):
    error_code = "error.sessions.not_eligible_for_ksgo_login"

    def __init__(self, session_id: int) -> None:
        super().__init__(
            detail={
                "session_id": session_id,
                "hint": "Session must be forever-spamblock, not frozen, not deleted, not disabled.",
            },
        )


class SessionAlreadyImportedError(UseCaseError):
    error_code = "error.sessions.already_imported"

    def __init__(
        self,
        session_id: int | None = None,
        phone_number: str | None = None,
    ) -> None:
        detail: dict = {}
        if session_id is not None:
            detail["session_id"] = session_id
        if phone_number is not None:
            detail["phone_number"] = phone_number
        super().__init__(detail=detail)

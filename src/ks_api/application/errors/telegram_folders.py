"""Telegram folders application-level error definitions (orchestration errors)."""

from __future__ import annotations

from ks_api.application.errors.base import UseCaseError


class FolderCreationRPCError(UseCaseError):
    error_code = "error.telegram_folders.rpc_failed"

    def __init__(self, session_id: int, reason: str | None = None) -> None:
        detail: dict = {"session_id": session_id}
        if reason:
            detail["reason"] = reason
        super().__init__(detail=detail)


class FolderCreationForThemeError(UseCaseError):
    error_code = "error.telegram_folders.theme_creation_failed"

    def __init__(self, theme_id: int) -> None:
        super().__init__(detail={"theme_id": theme_id})


class FolderJoinInitialChatError(UseCaseError):
    error_code = "error.telegram_folders.join_initial_chat_failed"

    def __init__(self, chat_id: int, reason: str | None = None) -> None:
        detail: dict = {"chat_id": chat_id}
        if reason:
            detail["reason"] = reason
        super().__init__(detail=detail)


class FolderLimitReachedError(UseCaseError):
    error_code = "error.telegram_folders.limit_reached"

    def __init__(self, session_id: int) -> None:
        super().__init__(detail={"session_id": session_id})


class ChatsNotFoundError(UseCaseError):
    error_code = "error.telegram_folders.chats_not_found"

    def __init__(self, missing_ids: set[int]) -> None:
        super().__init__(detail={"missing_ids": sorted(missing_ids)})


class NoSessionCoverageError(UseCaseError):
    error_code = "error.telegram_folders.no_session_coverage"

    def __init__(self) -> None:
        super().__init__(detail={})


class NoUnassignedChatsError(UseCaseError):
    error_code = "error.telegram_folders.no_unassigned_chats"

    def __init__(self, theme_id: int) -> None:
        super().__init__(detail={"theme_id": theme_id})


class NoSessionsForThemeError(UseCaseError):
    error_code = "error.telegram_folders.no_sessions_for_theme"

    def __init__(self, theme_id: int) -> None:
        super().__init__(detail={"theme_id": theme_id})

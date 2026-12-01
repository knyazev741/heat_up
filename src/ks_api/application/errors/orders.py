"""Orders application-level error definitions (orchestration errors)."""

from __future__ import annotations

from ks_api.application.errors.base import UseCaseError


class OrderHasNoPostsError(UseCaseError):
    error_code = "error.orders.no_posts"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderHasNoThemesError(UseCaseError):
    error_code = "error.orders.no_themes"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderHasNoPrivateChatError(UseCaseError):
    error_code = "error.orders.no_private_chat"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderAIManagedError(UseCaseError):
    error_code = "error.orders.ai_managed"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderHasNoClientError(UseCaseError):
    error_code = "error.orders.no_client"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderNotEditableError(UseCaseError):
    error_code = "error.orders.not_editable"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderNoSessionError(UseCaseError):
    error_code = "error.orders.no_session"

    def __init__(self, order_id: int) -> None:
        super().__init__(detail={"order_id": order_id})


class OrderHasNoAccountAssignedError(UseCaseError):
    error_code = "error.orders.no_account_assigned"

    def __init__(self, order_id: int) -> None:
        super().__init__(
            detail={
                "order_id": order_id,
                "hint": "Order has no ks-go account assigned. Atomic acquire is performed inside POST /orders/{uid}/start.",
            },
        )


class NoAvailableKsGoAccountError(UseCaseError):
    error_code = "error.orders.no_available_ks_go_account"

    def __init__(self, order_id: int) -> None:
        super().__init__(
            detail={
                "order_id": order_id,
                "hint": "Все ks-go аккаунты заняты или недоступны.",
            },
        )


class PrivateReplyNoAccountError(UseCaseError):
    error_code = "error.orders.private_reply_no_account"

    def __init__(self, order_id: int) -> None:
        super().__init__(
            detail={
                "order_id": order_id,
                "hint": "Не передан account_id и у заказа нет ни одного сохранённого приватного сообщения, "
                "из которого можно вывести аккаунт-отправитель.",
            },
        )


class KsGoAccountNotEligibleError(UseCaseError):
    error_code = "error.orders.ks_go_account_not_eligible"

    def __init__(self, account_id: int, reason: str, available_account_ids: list[int]) -> None:
        super().__init__(
            detail={
                "account_id": account_id,
                "reason": reason,
                "available_account_ids": available_account_ids,
            },
        )


class ProfileApplyError(UseCaseError):
    """База ошибок применения профиля заказа к аккаунту KS-GO.

    detail: order_id / account_id / method (get_account, updateProfile,
    setUsername, setProfilePhoto, upload_file) / error (текст).
    """

    def __init__(self, *, order_id: int, account_id: int, method: str, error: str) -> None:
        super().__init__(
            detail={
                "order_id": order_id,
                "account_id": account_id,
                "method": method,
                "error": error,
            },
        )


class ProfileApplyTransientError(ProfileApplyError):
    """Временный сбой KS-GO/сети: причина уйдёт сама — celery ретраит."""

    error_code = "error.orders.profile_apply_transient"


class ProfileApplyFatalError(ProfileApplyError):
    """KS-GO отверг payload/медиа: те же байты дадут тот же отказ — не ретраим."""

    error_code = "error.orders.profile_apply_fatal"


class ProfileApplyAccountFrozenError(ProfileApplyError):
    """Аккаунт заморожен (ACCOUNT_FROZEN): не ретраим — incident, пауза заказа."""

    error_code = "error.orders.profile_apply_account_frozen"


class ProfileApplySourceMissingError(ProfileApplyError):
    """Файл пропал в storage KS-GO (SOURCE_MISSING): редкий ретрай, ks_api перезальёт."""

    error_code = "error.orders.profile_apply_source_missing"

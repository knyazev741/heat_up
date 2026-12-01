"""Posts application-level error definitions (orchestration errors)."""

from __future__ import annotations

from ks_api.application.errors.base import UseCaseError


class NestedPostAlternativeError(UseCaseError):
    """Альтернатива может быть только у базового объявления — глубина ровно 1.

    На этой инварианте держится клонирование заказа: копия переносит базовые
    посты и их прямых детей, так что «внук» был бы молча потерян.
    """

    error_code = "error.posts.nested_alternative"

    def __init__(self, alternative_for_id: int) -> None:
        super().__init__(detail={"alternative_for_id": alternative_for_id})


class OrderHasNestedAlternativesError(UseCaseError):
    """У заказа есть объявления глубже первого уровня — копия была бы неполной.

    Создать такое через API больше нельзя ([NestedPostAlternativeError]), но
    строки, заведённые до запрета, в базе остаться могли.
    """

    error_code = "error.posts.order_has_nested_alternatives"

    def __init__(self, order_id: int, *, expected: int, copied: int) -> None:
        super().__init__(detail={"order_id": order_id, "expected": expected, "copied": copied})

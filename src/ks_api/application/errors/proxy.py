from __future__ import annotations

from ks_api.application.errors.base import UseCaseError


class ProxyDisabledError(UseCaseError):
    error_code = "error.proxy.disabled"

    def __init__(self, proxy_id: int) -> None:
        super().__init__(detail={"proxy_id": proxy_id})


class NoEnabledProxiesError(UseCaseError):
    error_code = "error.proxy.no_enabled"

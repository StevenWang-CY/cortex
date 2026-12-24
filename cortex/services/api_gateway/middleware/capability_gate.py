"""Turns away whoever has no key, and whatever is too large, before anything is read.

A route asks for the key as well, but FastAPI looks only once it has read and parsed the
whole body. So without this anybody on this Mac could make Cortex read as much as they
like. That is also why it stands below the usual kind of middleware: it answers without
ever asking for the body.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from cortex.libs.auth import verify_token
from cortex.libs.logging.correlation import get_correlation_id
from cortex.services.api_gateway.auth import extract_token, log_auth_rejected

DEFAULT_PUBLIC_PATHS: frozenset[str] = frozenset({"/health", "/key/proof"})
"""Whoever starts Cortex asks whether it is there before they have a key, and nobody shows theirs
before Cortex has proven that it is Cortex."""

MAX_REQUEST_BODY_BYTES: int = 2 * 1024 * 1024
"""Far more than any honest request has. What is announced counts."""


class CapabilityGateMiddleware:
    def __init__(
        self, app: ASGIApp, *, public_paths: frozenset[str] = DEFAULT_PUBLIC_PATHS
    ) -> None:
        self._app = app
        self._public_paths = public_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (refused := self._refused(scope)) is not None:
            await refused(scope, receive, send)
        else:
            await self._app(scope, receive, send)

    def _refused(self, scope: Scope) -> JSONResponse | None:
        # A browser asks with OPTIONS whether it may ask, and shows no key for that.
        if scope["method"] == "OPTIONS" or scope["path"] in self._public_paths:
            return None
        headers = Headers(scope=scope)
        shown = extract_token(headers.get("authorization"), headers.get("x-cortex-auth-token"))
        if not shown or not verify_token(shown):
            log_auth_rejected(shown, path=scope["path"])
            return _answer(
                401, "Missing or invalid capability token", {"WWW-Authenticate": "Bearer"}
            )
        announced = headers.get("content-length", "0")
        if announced.isdecimal() and int(announced) > MAX_REQUEST_BODY_BYTES:
            return _answer(413, f"Request body exceeds {MAX_REQUEST_BODY_BYTES} bytes")
        return None


def _answer(code: int, detail: str, headers: dict[str, str] | None = None) -> JSONResponse:
    said = {"detail": detail, "correlation_id": get_correlation_id() or "-"}
    return JSONResponse(said, status_code=code, headers=headers)


__all__ = ["DEFAULT_PUBLIC_PATHS", "MAX_REQUEST_BODY_BYTES", "CapabilityGateMiddleware"]

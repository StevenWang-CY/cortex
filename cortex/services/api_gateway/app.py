"""The HTTP application: who may ask, how often, and what everybody's answer carries.

What can be asked is in :mod:`~.routes`, :mod:`~.context_routes`, :mod:`~.link_routes` and
:mod:`~.study_routes`. On its way there a request passes, from the outside in, the origin of a web page, the name it has
in the log, the key of this Mac and the limits. Whatever was added last to a FastAPI
application is passed first.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from cortex import __version__
from cortex.libs.logging.correlation import correlation_scope
from cortex.services.api_gateway import context_routes, link_routes, routes, study_routes
from cortex.services.api_gateway.auth import require_capability_token
from cortex.services.api_gateway.middleware.capability_gate import (
    DEFAULT_PUBLIC_PATHS,
    CapabilityGateMiddleware,
)
from cortex.services.api_gateway.middleware.rate_limit import RateLimitMiddleware
from cortex.services.api_gateway.reach import Reach
from cortex.services.api_gateway.request_ids import sanitize_correlation_id

_REQUEST_ID = "X-Cortex-Request-ID"
_DOCUMENTATION = {"docs_url": "/docs", "redoc_url": "/redoc", "openapi_url": "/openapi.json"}
_MAY_ASK = (
    r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?"
    r"|chrome-extension://[a-p]{32}"
    r"|moz-extension://[A-Za-z0-9-]+"
    r"|vscode-webview://[A-Za-z0-9-]+)$"
)
"""Extensions, and pages of this Mac. There is no session: the key is in a header that whoever
asks has to set, so no cookies are allowed for."""


class _Names(BaseHTTPMiddleware):
    """Every request has a name in the log, and the answer says which. Whoever asks may give it
    one. Whatever does not look like a name is replaced."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        given = sanitize_correlation_id(request.headers.get(_REQUEST_ID))
        with correlation_scope(given) as name:
            response = await call_next(request)
            response.headers[_REQUEST_ID] = name
            return response


async def _what_is_wrong(request: Request, error: Exception) -> JSONResponse:
    """Where a request is wrong, and why, but never what was sent: that may be what somebody is
    working on, and a number that JSON does not know would break the answer."""

    assert isinstance(error, RequestValidationError)
    told = ("type", "loc", "msg")
    mistakes = [{key: item[key] for key in told if key in item} for item in error.errors()]
    return JSONResponse({"detail": mistakes}, status_code=422)


def create_app(reach: Reach) -> FastAPI:
    # FastAPI serves its own documentation without asking for a key. So it is there only for
    # whoever has switched it on while developing.
    documentation = _DOCUMENTATION if reach.config.api.expose_api_docs else {}
    app = FastAPI(
        title="Cortex",
        description="What the programs of this Mac can ask of Cortex.",
        version=__version__,
        **{**dict.fromkeys(_DOCUMENTATION), **documentation},  # type: ignore[arg-type]
    )
    app.state.reach = reach
    app.state.began = reach.clock.monotonic_ns()
    app.add_exception_handler(RequestValidationError, _what_is_wrong)

    app.add_middleware(RateLimitMiddleware)
    # A route asks for the key as well, but only once the body has been read. Here nobody
    # without the key can make Cortex read anything. The documentation is opened in a browser,
    # which has no key to show.
    app.add_middleware(
        CapabilityGateMiddleware, public_paths=DEFAULT_PUBLIC_PATHS | set(documentation.values())
    )
    app.add_middleware(_Names)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=_MAY_ASK, allow_methods=["*"], allow_headers=["*"],
        expose_headers=[_REQUEST_ID],
    )  # fmt: skip

    # Only whether Cortex is there may be asked without the key: whoever starts it asks that
    # before it has one.
    app.include_router(routes.health_router)
    for router in (
        routes.router, context_routes.router, link_routes.router, study_routes.router
    ):  # fmt: skip
        app.include_router(router, dependencies=[Depends(require_capability_token)])
    return app


__all__ = ["create_app"]

"""How often in a minute something may be asked for that costs more than an answer.

Whoever goes on too fast is told ``429`` and in how many seconds there is room again. Each
address and each route in the table has a count of its own, over the last sixty seconds.
What is not in the table is not counted, and neither is anybody without the key of this
Mac: all programs here have the same address, and any page could use up what the others
may ask for.
"""

from __future__ import annotations

import logging
import math
import time
from collections import defaultdict, deque
from collections.abc import Callable

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from cortex.libs.auth import verify_token
from cortex.libs.logging.correlation import get_correlation_id
from cortex.libs.logging.structured import EventType
from cortex.services.api_gateway.auth import extract_token

logger = logging.getLogger(__name__)


DEFAULT_LIMITS: dict[str, int] = {
    "/privacy/context/confirm": 30,  # costs money
    "/shutdown": 5,
    # Each of these goes to the relay, which has limits of its own for whoever knocks.
    "/link/code": 6,
    "/link/code/hide": 12,
    "/link/answer": 6,
    "/link/join": 6,
    "/link/join/stop": 12,
    "/link/name": 12,
    "/link/unlink": 12,
    "/link/leave": 6,
    "/link/share": 30,
    "/link/apart": 30,
    "/link/door": 6,
    "/link/retry": 12,
}

WINDOW_SECONDS: float = 60.0


def _has_the_key(request: Request) -> bool:
    key = extract_token(
        request.headers.get("authorization"), request.headers.get("x-cortex-auth-token")
    )
    return bool(key) and verify_token(key)


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        limits: dict[str, int] | None = None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(app)
        self._limits = dict(DEFAULT_LIMITS if limits is None else limits)
        self._now = now
        self._asked: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint,
    ) -> Response:
        route = request.url.path
        if route not in self._limits or not _has_the_key(request):
            return await call_next(request)
        # Whoever has no address is counted together with all others who have none.
        address = request.client.host if request.client else ""
        wait = self._count(address, route)
        if wait is None:
            return await call_next(request)
        name = get_correlation_id() or "-"
        logger.warning(
            "%s route=%s retry_after=%d cid=%s", EventType.RATE_LIMITED.value, route, wait, name
        )
        return JSONResponse(
            {
                "error": "rate_limited", "route": route, "retry_after_seconds": wait,
                "correlation_id": name,
            },
            status_code=429,
            headers={"Retry-After": str(wait)},
        )  # fmt: skip

    def _count(self, address: str, route: str) -> int | None:
        """Count it, or say in how many seconds there is room again."""

        now, asked = self._now(), self._asked[address, route]
        while asked and asked[0] <= now - WINDOW_SECONDS:
            asked.popleft()
        if len(asked) < self._limits[route]:
            asked.append(now)
            return None
        return max(1, math.ceil(asked[0] + WINDOW_SECONDS - now))


__all__ = ["DEFAULT_LIMITS", "RateLimitMiddleware", "WINDOW_SECONDS"]

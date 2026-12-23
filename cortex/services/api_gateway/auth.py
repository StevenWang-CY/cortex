"""The key of this Mac, as whoever asks over HTTP shows it.

Every program of Cortex can read the key from a file that belongs to the person. A page in
a browser cannot, although it can reach this Mac. The key is shown in either of two
headers: ``Authorization: Bearer <key>`` or ``X-Cortex-Auth-Token: <key>``.
"""

from __future__ import annotations

import logging

from fastapi import Header, HTTPException, Request, status

from cortex.libs.auth import verify_token
from cortex.libs.logging.correlation import get_correlation_id
from cortex.libs.logging.structured import EventType

logger = logging.getLogger(__name__)

_BEARER = "Bearer "


def extract_token(authorization: str | None, x_cortex_auth_token: str | None) -> str | None:
    """The key that was shown, whether it is the right one or not."""

    if authorization and authorization.startswith(_BEARER):
        if shown := authorization.removeprefix(_BEARER).strip():
            return shown
    return (x_cortex_auth_token or "").strip() or None


async def require_capability_token(
    request: Request,
    authorization: str | None = Header(default=None),
    x_cortex_auth_token: str | None = Header(default=None),
) -> None:
    """What every route depends on that not everybody may ask."""

    shown = extract_token(authorization, x_cortex_auth_token)
    if not shown or not verify_token(shown):
        log_auth_rejected(shown, path=request.url.path)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid capability token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def log_auth_rejected(shown: str | None, *, path: str) -> None:
    """Somebody has tried the door. It is always said here, whoever has turned them away,
    so that there is one place to watch."""

    logger.warning(
        "%s reason=%s path=%s cid=%s",
        EventType.AUTH_REJECTED.value,
        "invalid" if shown else "missing",
        path,
        get_correlation_id() or "-",
    )


__all__ = ["extract_token", "log_auth_rejected", "require_capability_token"]

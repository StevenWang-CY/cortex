"""Who may come in.

Any program on this Mac can open a connection, and so can any web page. So a page is
turned away by where it comes from, before anything is said. Everybody else has to show the
key of this Mac, which only programs of this person can read, and to speak a version of the
protocol that Cortex speaks too.
"""

from __future__ import annotations

import http
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from cortex.libs.auth import verify_token
from cortex.libs.logging.structured import EventType
from cortex.libs.schemas.protocol import (
    AuthOkPayload,
    AuthRequestPayload,
    ProtocolErrorPayload,
    negotiate_protocol,
)

logger = logging.getLogger(__name__)

DEADLINE = 30.0
"""Seconds. Whoever has not shown the key by then is no client of ours."""
OURS = ("chrome-extension://", "moz-extension://", "vscode-webview://")
"""Where a page has to come from. A program that is no browser does not say."""

NO_KEY = 1011
"""The close code for whoever has no key, or a wrong one."""
NO_PROTOCOL = 1002


@dataclass(frozen=True, slots=True)
class Welcome:
    """The key was right."""

    protocol: str
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Refusal:
    """Not in here. ``payload`` is what they are told, if there is something to tell."""

    code: int
    reason: str
    payload: dict[str, Any] | None = None


def is_ours(origin: str | None) -> bool:
    return origin is None or origin.startswith(OURS)


async def turn_pages_away(_connection: object, request: Request) -> Response | None:
    """Before the connection is made: 403 for every page that is not one of ours."""

    origin = request.headers.get("Origin")
    if is_ours(origin):
        return None
    logger.warning("A page from %r wanted to connect", origin)
    return Response(http.HTTPStatus.FORBIDDEN.value, "Forbidden", Headers(), b"")


def admit(said: Mapping[str, Any], who: str) -> Welcome | Refusal:
    """Look at the key and at the protocols on offer."""

    if not verify_token(said.get("auth_token")):
        logger.warning("%s client=%s", EventType.AUTH_REJECTED.value, who)
        return Refusal(NO_KEY, "invalid auth token")
    try:
        offers = AuthRequestPayload.model_validate(dict(said)).offers()
    except ValidationError:
        error = ProtocolErrorPayload(code="malformed_protocol", offered_protocol_versions=[])
        return Refusal(NO_PROTOCOL, "malformed protocol offer", error.model_dump(mode="json"))
    protocol = negotiate_protocol(offers)
    if protocol is None:
        error = ProtocolErrorPayload(
            code="unsupported_protocol", offered_protocol_versions=offers
        )
        return Refusal(NO_PROTOCOL, "unsupported protocol", error.model_dump(mode="json"))
    return Welcome(protocol, welcome(protocol))


def welcome(protocol: str) -> dict[str, Any]:
    answer = AuthOkPayload.model_validate({"selected_protocol_version": protocol})
    return answer.model_dump(mode="json")


__all__ = ["DEADLINE", "NO_KEY", "Refusal", "Welcome", "admit", "is_ours", "turn_pages_away", "welcome"]

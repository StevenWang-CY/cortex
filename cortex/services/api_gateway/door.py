"""Who may come in.

Any program on this Mac can open a connection, and so can any web page. So a page is
turned away by where it comes from, before anything is said. Everybody else has to speak a
version of the protocol that Cortex speaks too, and to prove that they know the key of this
Mac, which only programs of this person can read. Cortex proves the same to them, and does it
first: they cannot know who listens here. How that goes, and what stops somebody in between,
is in :mod:`cortex.libs.auth.greeting`.
"""

from __future__ import annotations

import http
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from cortex.libs.auth import load_token_or_none
from cortex.libs.auth.greeting import Greeting, new_nonce
from cortex.libs.logging.structured import EventType
from cortex.libs.schemas.protocol import (
    Auth,
    ClientProof,
    CortexProof,
    ProtocolErrorPayload,
    negotiate_protocol,
)
from cortex.libs.schemas.ws_message_types import MessageType

logger = logging.getLogger(__name__)

DEADLINE = 30.0
"""Seconds for the whole greeting. Whoever has not proven by then that they know the key is no
client of ours."""
OURS = ("chrome-extension://", "moz-extension://", "vscode-webview://")
"""Where a page has to come from. A program that is no browser does not say."""

NO_KEY = 1011
"""The close code for whoever cannot prove that they have the key, or has another one."""
NO_PROTOCOL = 1002


@dataclass(frozen=True, slots=True)
class Answer:
    """Go on. This is what Cortex says to it."""

    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Welcome:
    """They know the key."""

    protocol: str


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


class Visitor:
    """Somebody at the door, from their first word until they are in or sent away.

    ``at`` is where they have reached Cortex, and ``listening_ms`` says for how long it has
    listened there. The key is read anew for each proof: if there is another one meanwhile,
    nobody comes in with the old one.
    """

    def __init__(self, at: str, listening_ms: Callable[[], int], name: str) -> None:
        self._at = at
        self._listening_ms = listening_ms
        self._name = name
        self._greeting: Greeting | None = None
        """What Cortex has given its proof for. It waits for the other one."""

    def says(self, about: str, said: Mapping[str, Any]) -> Answer | Welcome | Refusal:
        if self._greeting is None and about == MessageType.AUTH.value:
            return self._greet(said)
        if self._greeting is not None and about == MessageType.AUTH_PROOF.value:
            return self._look_at(said, self._greeting)
        logger.warning("Somebody said %s before they were let in", about)
        return Refusal(NO_KEY, "auth required")

    def _greet(self, said: Mapping[str, Any]) -> Answer | Refusal:
        """They want to come in, and Cortex proves that it is Cortex."""

        try:
            offer = Auth.model_validate(dict(said))
        except ValidationError:
            return _not_understood("malformed_protocol", [])
        protocol = negotiate_protocol(offer.supported_protocol_versions)
        if protocol is None:
            return _not_understood("unsupported_protocol", offer.supported_protocol_versions)
        if offer.nonce is None:
            return _not_understood("malformed_protocol", offer.supported_protocol_versions)
        key = load_token_or_none()
        if key is None:
            logger.warning("Nobody can be let in, because there is no key")
            return Refusal(NO_KEY, "there is no key")
        self._greeting = greeting = Greeting(
            protocol, offer.nonce, new_nonce(), self._at, self._listening_ms()
        )
        proof = CortexProof(
            selected_protocol_version=protocol, nonce=greeting.cortex_nonce,
            listening_ms=greeting.listening_ms, proof=greeting.proof(key, "cortex"),
        )  # fmt: skip
        return Answer(proof.model_dump(mode="json"))

    def _look_at(self, said: Mapping[str, Any], greeting: Greeting) -> Welcome | Refusal:
        """They have answered. It is right only if they have the key that there is now."""

        key = load_token_or_none()
        try:
            shown = ClientProof.model_validate(dict(said)).proof
        except ValidationError:
            shown = ""
        if key is None or not greeting.is_proven(key, "client", shown):
            logger.warning("%s client=%s", EventType.AUTH_REJECTED.value, self._name)
            return Refusal(NO_KEY, "invalid proof")
        return Welcome(greeting.version)


def _not_understood(
    code: Literal["unsupported_protocol", "malformed_protocol"], offered: list[str]
) -> Refusal:
    error = ProtocolErrorPayload(code=code, offered_protocol_versions=offered)
    return Refusal(NO_PROTOCOL, code.replace("_", " "), error.model_dump(mode="json"))


__all__ = [
    "DEADLINE", "NO_KEY", "OURS", "Answer", "Refusal", "Visitor", "Welcome", "is_ours",
    "turn_pages_away",
]  # fmt: skip

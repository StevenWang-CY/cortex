"""One question to a provider, over Anthropic's SDK, and what became of it.

This is the only module that loads the SDK. What comes out of it is an answer or a trouble, in
types of our own. The errors of the SDK stay in here, because they carry the whole request, with
the key in its headers.

*   **A connection for one question.** It is opened for it and closed after it. A few times a day
    somebody asks, and a connection that is kept from one time to the next is a dead one.
*   **To the address that was read, with what is ours, and nothing else.** The SDK would take
    another address and more headers from the environment, and follow a redirect with the key in
    its hand. It does none of that here.
*   **The network says whether anything went.** An error can only guess at it.
*   **It ends.** Neither a provider that never answers nor one that never stops can hold Cortex up.
*   **Nobody tries twice in here**, neither the SDK nor this module.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal

from cortex.libs.llm.keys import Pass
from cortex.libs.llm.models import Used
from cortex.libs.llm.providers import Provider, Route

if TYPE_CHECKING:
    import httpx

_CONNECTS_WITHIN: Final = 10.0
"""Seconds."""
_ENDS: Final = 180.0
"""Seconds after which a request is broken off, whether or not somebody still waits for it. Before
Claude begins, the form of the answer has to be prepared. Amazon needs up to ninety for that, once
a day, and asks for two minutes of patience."""
_LARGEST: Final = 1_000_000
"""Bytes, as they are when they are unpacked. An answer has some thousand."""

KeyAnswer = Literal[
    "works", "refused", "workspace_missing", "account_limit", "no_answer", "unknown"
]
"""``refused``: with this key nobody can ask Claude. ``workspace_missing``: neither with this one,
because it is for a whole organization. ``account_limit``: the account behind it has no money left,
or has reached a limit of its own. ``no_answer``: the provider could not be asked. ``unknown``: it
has no such question, and only the first request will show it."""


class Departure:
    """Whether one request has left this Mac, or a part of it."""

    def __init__(self) -> None:
        self.went = False

    async def attach(self, request: httpx.Request) -> None:
        request.extensions = {**request.extensions, "trace": self._hear}

    async def _hear(self, event: str, details: Mapping[str, Any]) -> None:
        # A proxy is first asked for a connection, and learns no more than the name of the
        # provider from that.
        asked = getattr(details.get("request"), "method", b"")
        if event.endswith("send_request_headers.started") and asked != b"CONNECT":
            self.went = True


@dataclass(frozen=True, slots=True)
class Heard:
    """An answer. ``stopped`` says why it ends, and ``used`` what it has cost, if it says so."""

    stopped: str
    text: str | None = field(repr=False)
    used: Used | None


@dataclass(frozen=True, slots=True)
class Trouble:
    """Why there is no answer. Nothing of the person's is in it, and no key."""

    reason: str
    """One of those that :mod:`cortex.services.llm_engine.client` explains."""
    temporary: bool = False
    """The same question may be answered a little later."""
    after: float = 0.0
    """So many seconds the provider wants somebody to wait."""
    status: int | None = None
    may_cost: bool = False
    """Claude may have worked on it, and nobody can say for how much."""


async def ask(
    route: Route, shown: Pass, body: Mapping[str, Any], departure: Departure
) -> Heard | Trouble:
    """Send one request. How long somebody waits for it is for whoever calls this."""

    try:
        async with asyncio.timeout(_ENDS), _connected(route, shown, departure) as client:
            # The SDK tells the provider how long it is waited for, but only if it is said here.
            answer = await client.messages.create(**body, timeout=client.timeout)
    except TimeoutError:
        return Trouble("out_of_time", may_cost=True)
    except Exception as error:
        return _trouble(error, departure.went, route.provider)
    return _heard(answer)


async def ask_about_the_key(route: Route, shown: Pass) -> KeyAnswer:
    """Whether a key works, by a question that costs nothing. Only the key goes along."""

    departure = Departure()
    try:
        async with _connected(route, shown, departure) as client:
            await client.models.list(limit=1, timeout=client.timeout)
    except Exception as error:
        trouble = _trouble(error, departure.went, route.provider)
        if trouble.reason == "workspace_missing":
            return "workspace_missing"
        turned_away = trouble.status in range(400, 500) and not trouble.temporary
        return "refused" if turned_away else "no_answer"
    return "works"


def about_the_key(came: Heard | Trouble) -> KeyAnswer | None:
    """What came back from a request, as an answer to the same question. Most trouble is none."""

    if isinstance(came, Heard):
        return "works"
    said: dict[str, KeyAnswer] = {
        "auth_error": "refused", "workspace_missing": "workspace_missing",
        "account_limit": "account_limit",
    }  # fmt: skip
    return said.get(came.reason)


def load() -> None:
    """Load the SDK, which takes a moment, and make it hold its tongue.

    It would write down every request, word for word, as soon as somebody wants to read more
    in the log.
    """

    import anthropic  # noqa: F401

    for name in ("anthropic", "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    _certificates()


# -- the connection ---------------------------------------------------------


@asynccontextmanager
async def _connected(route: Route, shown: Pass, departure: Departure) -> AsyncIterator[Any]:
    await asyncio.to_thread(load)
    import anthropic
    import httpx

    async with httpx.AsyncClient(
        verify=_certificates(),
        follow_redirects=False,
        timeout=httpx.Timeout(_ENDS, connect=_CONNECTS_WITHIN),
        event_hooks={"request": [departure.attach], "response": [_read]},
    ) as http:
        client: Any = getattr(anthropic, route.provider.speaker)(
            **route.provider.shows(shown, route.region), base_url=route.address, max_retries=0,
            http_client=http,
        )  # fmt: skip
        # These come from ANTHROPIC_CUSTOM_HEADERS. Whoever has set that meant another program.
        client._custom_headers = {}
        yield client


@lru_cache(maxsize=1)
def _certificates() -> Any:
    """Who can prove to be the provider. It goes by the list that comes with the library, or by
    the file that SSL_CERT_FILE names. The Keychain is not asked, so somebody in between is not
    trusted, even if a company has seen to it that its Macs do. To read the list takes longer than
    anything else about a connection."""

    import httpx

    return httpx.create_ssl_context()


async def _read(response: httpx.Response) -> None:
    """Read an answer to its end, or to where it is longer than any can be."""

    read = bytearray()
    async for part in response.aiter_bytes():
        read += part
        if len(read) > _LARGEST:
            raise ValueError("no answer is as long as that")
    response._content = bytes(read)


# -- the answer -------------------------------------------------------------


def _heard(answer: Any) -> Heard:
    """The last text counts. Before it may stand what Claude has thought, or a first try."""

    content = getattr(answer, "content", None)
    texts = [
        block.text
        for block in (content if isinstance(content, list) else ())
        if getattr(block, "type", None) == "text" and isinstance(getattr(block, "text", None), str)
    ]
    stopped = str(getattr(answer, "stop_reason", None) or "")
    return Heard(
        stopped=stopped if stopped.isidentifier() else "",
        text=texts[-1] if texts else None,
        used=_used(getattr(answer, "usage", None)),
    )


def _used(usage: Any) -> Used | None:
    """What the answer says that it has used, or ``None`` if it does not say so."""

    def tokens(name: str) -> int | None:
        count = getattr(usage, name, None)
        return count if type(count) is int and count >= 0 else None

    asked, answered = tokens("input_tokens"), tokens("output_tokens")
    if asked is None or answered is None:
        return None
    return Used(
        asked, answered,
        from_cache=tokens("cache_read_input_tokens") or 0,
        into_cache=tokens("cache_creation_input_tokens") or 0,
    )  # fmt: skip


# -- trouble ----------------------------------------------------------------

_BY_STATUS: Final[Mapping[int, str]] = MappingProxyType(
    {
        401: "auth_error", 403: "auth_error", 402: "account_limit", 404: "model_unavailable",
        413: "context_window_exceeded", 429: "busy", 503: "busy", 529: "busy",
        408: "server_error", 409: "server_error", 424: "server_error",
    }
)  # fmt: skip
"""Everything else from 500 on is an error of the server, and every other one of ours."""
_TEMPORARY: Final = frozenset({"busy", "server_error", "invalid_response"})
_RAN_OUT_THERE: Final = frozenset({408, 504})
"""Claude has worked on it until somebody at the provider broke it off."""


def _trouble(error: Exception, went: bool, provider: Provider) -> Trouble:
    import anthropic

    if isinstance(error, anthropic.APIStatusError):
        return _refused(error, provider)
    if isinstance(error, anthropic.APIConnectionError):
        # Before anything went, nobody was there. After it, somebody may be at work on it.
        reason = "no_answer" if went else "no_connection"
        return Trouble(reason, temporary=True, may_cost=went)
    if went:
        # There was an answer, and it is not in the form that every answer has.
        return Trouble("invalid_response", temporary=True, may_cost=True)
    return Trouble("failed")


def _refused(error: Any, provider: Provider) -> Trouble:
    status: int = error.status_code
    usual = _BY_STATUS.get(status, "server_error" if status >= 500 else "bad_request")
    reason = next((reason for words, reason in provider.says if words in str(error)), usual)
    headers = error.response.headers
    return Trouble(
        reason,
        temporary=reason in _TEMPORARY and headers.get("x-should-retry") != "false",
        after=_seconds(headers.get("retry-after")),
        status=status,
        may_cost=reason == "invalid_response"
        or status in _RAN_OUT_THERE
        or error.type == "timeout_error",
    )


def _seconds(wanted: str | None) -> float:
    try:
        return max(0.0, float(wanted or 0))
    except ValueError:
        return 0.0


__all__ = [
    "Departure", "Heard", "KeyAnswer", "Trouble", "about_the_key", "ask", "ask_about_the_key", "load",
]

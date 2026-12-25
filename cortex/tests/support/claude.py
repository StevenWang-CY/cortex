"""Whoever Claude is asked through, played by a small server on this Mac.

It speaks HTTP as they do, so that the SDK that is asked is the real one. It writes down whatever
arrives, and answers what a test has laid out, one reply after the other. Nothing in here can
reach anybody else, and nothing asks the Keychain.
"""

from __future__ import annotations

import asyncio
import json
import ssl
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any, Self

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import LLMConfig, LLMPrivacyConfig
from cortex.libs.llm import providers
from cortex.libs.llm.keys import Keys
from cortex.libs.ports.spending import MICROS
from cortex.libs.ports.went import Question, Went
from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.utils import secrets
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.llm_engine.cleaning import clean
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.tests.support.limits import Limits

KEY = "sk-ant-api03-" + "Ab3dEf6h" * 11
"""It looks like one, and opens nothing."""
AGREED = LLMPrivacyConfig(
    planner_mode="external_redacted", external_context_enabled=True,
    consent_revision="context-disclosure-v1",
)  # fmt: skip

PARSER = "/Users/somebody/shop/parser.py"
FACTS = Facts(
    "The same error for eight minutes.",
    "parser.py, line 88 (Pyright, reportCallIssue): 'str' object is not callable",
    "open reportCallIssue in the Pyright manual, github.com",
    "same error",
    ("The error came up at 15:19 in parser.py, and has been there since.",),
    PARSER, 88,
)  # fmt: skip
CODE = """\
def parse_row(row):
    str = row[0]
    name = str.strip()
    if not name:
        return None
    # The second cell is a number.
    count = row[1]
    log(name)
    return str(count)
"""
EDITOR = EditorContext(
    file_path=PARSER, visible_range=(80, 88), symbol_at_cursor="parse_row", visible_code=CODE,
    diagnostics=[
        Diagnostic(
            severity="error", message="'str' object is not callable", line=88, source="Pyright",
            code="reportCallIssue",
        ),
        Diagnostic(severity="error", message="\"log\" is not defined", line=87, source="Pyright"),
        Diagnostic(severity="warning", message="a warning of theirs", line=86),
    ],
)  # fmt: skip
WORK = TaskContext(
    active_app="vscode",
    goal="finish the parser",
    editor_context=EDITOR,
    browser_context=BrowserContext(
        active_tab_title="Rain",
        active_tab_url="https://www.youtube.com",
        all_tabs=[
            TabInfo(tab_id=4, page="a" * 16, title="Rain", url="https://www.youtube.com", is_active=True),
            TabInfo(tab_id=9, page="b" * 16, title="str.split", url="https://docs.python.org"),
        ],
    ),
)  # fmt: skip


def outbound(
    facts: Facts = FACTS, editor: EditorContext | None = EDITOR, *, code: bool = True
) -> Outbound:
    return clean(facts, editor, code=code)


# -- what comes back --------------------------------------------------------

ANSWER: dict[str, str] = {
    "headline": "A name hides the function str.",
    "summary": "Give the variable in line 81 another name, and the function is back.",
    "page": "https://docs.python.org/3/library/functions.html",
    "name": "functions in the Python docs",
    "search": "python str object is not callable, variable hides built-in function",
}
NOTHING = dict.fromkeys(ANSWER, "")
"""Claude knows nothing that would help more."""
SPENT = {"input_tokens": 1_200, "output_tokens": 180}


def text(answer: Any = ANSWER) -> dict[str, Any]:
    return {"type": "text", "text": answer if isinstance(answer, str) else json.dumps(answer)}


def message(*content: dict[str, Any], stopped: str = "end_turn", **changes: Any) -> dict[str, Any]:
    """A whole answer, as Anthropic writes it."""

    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude",
        "content": list(content) or [text()], "stop_reason": stopped, "stop_sequence": None,
        "usage": dict(SPENT), **changes,
    }  # fmt: skip


def refused(kind: str, words: str = "no", **details: Any) -> dict[str, Any]:
    """An error, as Anthropic writes it."""

    error = {"type": kind, "message": words, **({"details": details} if details else {})}
    return {"type": "error", "error": error, "request_id": "req_1"}


@dataclass
class Reply:
    body: Any = field(default_factory=message)
    status: int = 200
    headers: Mapping[str, str] = field(default_factory=dict)
    after: float = 0.0
    """Seconds until it comes."""
    held: bool = False
    """It comes when the test lets it go, with ``Server.let_go``."""
    cut: bool = False
    """The connection ends in the middle of it."""
    drips: bool = False
    """It comes letter by letter, and never ends."""
    last: bool = False
    """After it nobody is there any more."""
    kind: str = "application/json"


NEVER = Reply(after=float("inf"))


@dataclass(frozen=True)
class Arrived:
    method: str
    path: str
    headers: dict[str, str]
    body: Any


def certificate(folder: Path) -> ssl.SSLContext:
    """With this a server says that it is ``localhost``, and nobody else says so."""

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    signed = (
        x509.CertificateBuilder(name, name, key.public_key(), x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    file = folder / "localhost.pem"
    pem = serialization.Encoding.PEM
    file.write_bytes(
        key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        + signed.public_bytes(pem)
    )
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(file)
    return context


class Server:
    """``replies`` in the order in which they are given. ``seen`` is what has arrived."""

    def __init__(self, *replies: Reply, tls: ssl.SSLContext | None = None) -> None:
        self.replies = list(replies)
        self.seen: list[Arrived] = []
        self.left = 0
        """Connections that the other side has closed."""
        self.port = 0
        self._tls = tls
        self._may_go = asyncio.Event()
        self._server: asyncio.Server | None = None
        self._talking: set[asyncio.Task[Any]] = set()

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._talk, "127.0.0.1", 0, ssl=self._tls)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_: object) -> None:
        assert self._server is not None
        self._server.close()
        for task in list(self._talking):
            task.cancel()
        await asyncio.gather(*self._talking, return_exceptions=True)

    @property
    def address(self) -> str:
        return f"https://localhost:{self.port}" if self._tls else f"http://127.0.0.1:{self.port}"

    def let_go(self) -> None:
        """Whoever waits for a reply that is held has it now."""

        self._may_go.set()

    async def is_left(self, times: int = 1) -> None:
        """Wait until so many connections were closed by the other side. This side hears of it a
        moment later."""

        async with asyncio.timeout(5):
            while self.left < times:
                await asyncio.sleep(0.005)

    async def _talk(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None
        self._talking.add(task)
        try:
            while head := await reader.readuntil(b"\r\n\r\n"):
                arrived = await self._read(head.decode("latin-1"), reader)
                self.seen.append(arrived)
                reply = self.replies.pop(0) if self.replies else Reply(refused("api_error"), 500)
                if reply.after and not await self._waited(asyncio.sleep(reply.after), reader):
                    return
                if reply.held and not await self._waited(self._may_go.wait(), reader):
                    return
                if reply.last and self._server is not None:
                    self._server.close()
                writer.write(_written(reply))
                await writer.drain()
                while reply.drips and await self._waited(asyncio.sleep(0.05), reader):
                    writer.write(b" ")
                if reply.cut or reply.drips:
                    return
        except (asyncio.IncompleteReadError, ConnectionError):
            self.left += 1
        finally:
            writer.close()
            self._talking.discard(task)

    async def _waited(
        self, what: Coroutine[Any, Any, object], reader: asyncio.StreamReader
    ) -> bool:
        """``False`` if the other side has gone meanwhile."""

        gone, happened = asyncio.ensure_future(reader.read(1)), asyncio.ensure_future(what)
        try:
            await asyncio.wait({gone, happened}, return_when=asyncio.FIRST_COMPLETED)
            left = gone.done()
        finally:
            for one in (gone, happened):
                one.cancel()
            await asyncio.gather(gone, happened, return_exceptions=True)
        self.left += left
        return not left

    async def _read(self, head: str, reader: asyncio.StreamReader) -> Arrived:
        first, *lines = head.split("\r\n")
        method, path, _ = first.split(" ")
        headers = {
            name.lower(): value.strip()
            for name, _, value in (line.partition(":") for line in lines if line)
        }
        body = await reader.readexactly(int(headers.get("content-length", 0)))
        is_json = headers.get("content-type", "").startswith("application/json")
        return Arrived(method, path, headers, json.loads(body) if body and is_json else body)


def _written(reply: Reply) -> bytes:
    body = reply.body if isinstance(reply.body, bytes) else (
        reply.body if isinstance(reply.body, str) else json.dumps(reply.body)
    ).encode()  # fmt: skip
    length = 10**9 if reply.drips else len(body)
    headers = {
        "content-type": reply.kind, "content-length": str(length), "connection": "keep-alive",
        **reply.headers,
    }  # fmt: skip
    lines = [
        f"HTTP/1.1 {reply.status} So",
        *(f"{name}: {value}" for name, value in headers.items()),
    ]
    return (
        "\r\n".join(lines).encode() + b"\r\n\r\n" + (body[: len(body) // 2] if reply.cut else body)
    )


# -- somebody who asks ------------------------------------------------------


class NoKeychain:
    """A Keychain that a test has filled. ``silent``: it does not answer."""

    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        self.kept: dict[tuple[str, str], str] = {}
        self.silent = False
        self.asked = 0
        patch.setattr(secrets, "read", self.read)

    def read(self, service: str, account: str, *, within: float = 0.0) -> str | None:
        self.asked += 1
        if self.silent:
            raise secrets.KeychainSilent("a test wants it to be")
        return self.kept.get((service, account))

    def keep(self, provider: str, key: str) -> None:
        place = providers.PROVIDERS[provider].opens  # type: ignore[index]
        assert isinstance(place, Keys)
        self.kept[place.service, place.account] = key


def stand_in(patch: pytest.MonkeyPatch, address: str) -> None:
    """Whoever is asked from now on, it is ``address``."""

    patch.setenv("NO_PROXY", "127.0.0.1,localhost")
    table = {
        name: replace(
            row,
            places=tuple(
                replace(place, address=address + ("/v1" if name == "vertex" else ""))
                for place in row.places
            ),
        )
        for name, row in providers.PROVIDERS.items()
    }
    patch.setattr(providers, "PROVIDERS", MappingProxyType(table))


class Paper:
    """What went, on a sheet of paper. ``full``: nothing can be written on it any more."""

    def __init__(self) -> None:
        self.went: dict[str, Went] = {}
        self.full = False

    async def goes(self, name: str, question: Question, micros: int) -> None:
        self._can_be_written_on()
        self.went[name] = Went(name, 0, question, micros=micros, at_most=True)

    async def ends(
        self, name: str, came: str, *, answer: str = "", micros: int = 0, at_most: bool = False
    ) -> bool:
        self._can_be_written_on()
        if name not in self.went:
            return False
        self.went[name] = replace(
            self.went[name], came=came, answer=answer, micros=micros, at_most=at_most
        )
        return True

    async def stays(self, name: str) -> None:
        self._can_be_written_on()
        del self.went[name]

    def _can_be_written_on(self) -> None:
        if self.full:
            raise OSError("the disk is full")


class Desk:
    """A planner with a key, a server in the place of the provider, and some dollars."""

    def __init__(
        self, patch: pytest.MonkeyPatch, server: Server, *, dollars: float | None = 20.0,
        **config: Any,
    ) -> None:  # fmt: skip
        stand_in(patch, server.address)
        self.server = server
        self.keychain = NoKeychain(patch)
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        self.money = Limits(self.clock)
        self.allow(dollars)
        self.config = LLMConfig(**{"privacy": AGREED, **config})
        if self.config.provider != "vertex":
            self.keychain.keep(self.config.provider, KEY)
        self.paper = Paper()
        self.heard: list[str] = []
        """What came of each, in a word."""
        self.planner = AnthropicPlanner(
            self.config, clock=self.clock, spending=self.money, book=self.paper,
            heard=self.heard.append,
        )  # fmt: skip

    def allow(self, dollars: float | None) -> None:
        micros = None if dollars is None else round(dollars * MICROS)
        self.money.set_limits(an_hour=1, micros=micros)

    async def asks(self, within: float = 8.0, what: Outbound | None = None) -> InterventionPlan:
        return await self.planner.write_plan(what or outbound(), within=within)

    async def fails(self, within: float = 8.0, what: Outbound | None = None) -> PlannerError:
        with pytest.raises(PlannerError) as error:
            await self.asks(within, what)
        return error.value

    @property
    def spent(self) -> int:
        """In millionths of a dollar."""

        return self.money.spent().micros

    async def settled(self) -> None:
        """Nothing is on its way any more."""

        async with asyncio.timeout(5):
            while self.planner._on_the_way:
                await asyncio.sleep(0.005)


Sit = Callable[..., Awaitable[Desk]]

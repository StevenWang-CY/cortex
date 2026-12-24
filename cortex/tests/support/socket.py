"""The other end of a connection to Cortex, without a network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping
from typing import Any, Self
from uuid import uuid4

from cortex.libs.auth import load_or_create_token
from cortex.services.api_gateway.websocket_server import WebSocketServer


class Socket:
    """What the server holds. ``hear`` takes every message it sends."""

    def __init__(self, hear: Callable[[dict[str, Any]], None]) -> None:
        self._hear = hear
        self._said: asyncio.Queue[str | None] = asyncio.Queue()
        self.closed: tuple[int, str] | None = None
        self.reads = asyncio.Event()
        """Whoever clears it has stopped reading."""
        self.reads.set()

    def put(self, raw: str) -> None:
        self._said.put_nowait(raw)

    async def send(self, raw: str) -> None:
        await self.reads.wait()
        if self.closed:
            raise ConnectionError("the connection has ended")
        self._hear(json.loads(raw))

    async def close(self, code: int = 1000, reason: str = "") -> None:
        if self.closed is None:
            self.closed = code, reason
        self._said.put_nowait(None)

    def __aiter__(self) -> Socket:
        return self

    async def __anext__(self) -> str:
        said = await self._said.get()
        if said is None:
            raise StopAsyncIteration
        return said


class Peer:
    """A client that says what a test tells it to, and writes down what it hears."""

    def __init__(
        self, server: WebSocketServer | None = None, kind: str = "desktop", name: str = ""
    ) -> None:
        self.kind = kind
        self.name = name or f"{kind}_{uuid4().hex[:8]}"
        self.program = ""
        """Which editor it is, if it is one and says so."""
        self.heard: list[dict[str, Any]] = []
        self.socket = Socket(self.hear)
        self._server = server
        self._answers: dict[str, Mapping[str, Any]] = {}
        self._served: asyncio.Task[None] | None = None

    def hear(self, frame: dict[str, Any]) -> None:
        """What Cortex says arrives here."""

        self.heard.append(frame)
        if frame["type"] in self._answers and frame["correlation_id"]:
            self.say(
                _ANSWERS.get(frame["type"], frame["type"]), frame["correlation_id"],
                **self._answers[frame["type"]],
            )  # fmt: skip

    def answers(self, question: str, **answer: Any) -> None:
        """From now on it answers this question like this."""

        self._answers[question] = answer

    def open(self) -> None:
        assert self._server is not None, "nobody has said to whom it connects"
        if self.socket.closed:
            self.socket = Socket(self.hear)
        self._served = asyncio.create_task(self._server._serve(self.socket))

    async def comes(self, server: WebSocketServer | None = None) -> Self:
        """Shows the key, says who it is, and is known when this returns."""

        self._server = there = server or self._server
        assert there is not None, "nobody has said to whom it connects"
        before = set(there.connected())
        self.open()
        self.say("AUTH", auth_token=load_or_create_token(), protocol_version="2.0")
        self.say(
            "IDENTIFY", client_type=self.kind, client_instance_id=self.name,
            **({"program": self.program} if self.program else {}),
        )  # fmt: skip
        await until(
            lambda: any(line.id == self.name and line not in before for line in there.connected())
        )
        return self

    async def goes(self) -> None:
        await self.socket.close()
        if self._served is not None:
            await self._served

    def say(self, what: str, answers: str | None = None, /, **payload: Any) -> None:
        frame = {"type": what, "payload": payload, "event_id": str(uuid4())}
        if answers:
            frame["correlation_id"] = answers
        self.socket.put(json.dumps(frame))

    def told(self, what: str) -> list[dict[str, Any]]:
        return [frame["payload"] for frame in self.heard if frame["type"] == what]

    async def hears(self, what: str, times: int = 1) -> dict[str, Any]:
        """Wait until it has heard this so often, and return the last of them."""

        await until(lambda: len(self.told(what)) >= times)
        return self.told(what)[-1]


_ANSWERS = {"CONTEXT_REQUEST": "CONTEXT_RESPONSE"}


async def until(true: Callable[[], object], within: float = 20.0) -> None:
    """Wait for something that other tasks are about to do. Fails if it takes very long, which is
    longer than a busy machine needs."""

    async with asyncio.timeout(within):
        while not true():
            await asyncio.sleep(0.001)


async def settled(moments: int = 10) -> None:
    """Let everybody who has something to do go on for a while."""

    for _ in range(moments):
        await asyncio.sleep(0)

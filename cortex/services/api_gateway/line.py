"""The line to one client.

Whoever has something to say puts it on the line and goes on. It is sent in that order by
a task of its own, so a client that is slow holds up nobody but itself. If it does not
read for too long, the line is cut, and the client can come again.

Of a document only the latest counts. One that is still waiting when the next one comes is
never sent.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from cortex.application.clock import Clock
from cortex.libs.ports.clients import Kind
from cortex.libs.schemas.ws_message import WSMessage
from cortex.libs.schemas.ws_message_types import MessageType

logger = logging.getLogger(__name__)

Send = Callable[[WSMessage], Awaitable[None]]
"""Hands one message over. Raises if the client is gone."""

PATIENCE = 5.0
"""Seconds for one message. Whoever takes longer has stopped reading."""
MOST = 500
"""Messages that wait. More of them mean the same."""
LATEST = frozenset(
    {
        MessageType.DAY_VIEW, MessageType.SUGGESTION_VIEW, MessageType.MACS_VIEW,
        MessageType.STATE_UPDATE, MessageType.CONNECTED,
    }
)  # fmt: skip
SLOW, GONE = "slow consumer", "send error"


@dataclass(slots=True)
class _Question:
    what: MessageType
    answer: asyncio.Future[Mapping[str, Any]]


class Line:
    """One client that has the key. It is ``ports.clients.Client`` once it has said
    who it is. ``cut`` ends the connection, and is told why."""

    def __init__(
        self,
        clock: Clock,
        send: Send,
        cut: Callable[[str], Coroutine[Any, Any, None]],
        protocol: str,
    ) -> None:
        self._clock = clock
        self._send = send
        self._cut = cut
        self.protocol = protocol
        self.id = ""
        self.kind: Kind = "desktop"
        self.program = ""
        self.since = clock.unix_ms()
        self.known = False
        """It has said who it is."""
        self.open = True
        self.counts = True
        """What it says is heard. That is also so once nothing can be sent to it any more: somebody may
        have pressed something right before the end, and that is only read now."""
        self._waiting: deque[WSMessage] = deque()
        self._questions: dict[str, _Question] = {}
        self._said = 0
        self._news = asyncio.Event()
        self._sending = asyncio.create_task(self._run(), name="cortex-line")

    def say(
        self, what: str, payload: Mapping[str, Any], *, answers: str | None = None
    ) -> None:
        if not self.open:
            return
        about = MessageType(what)
        if about in LATEST:
            self._waiting = deque(m for m in self._waiting if m.type != about.value)
        self._said += 1
        self._waiting.append(
            WSMessage.from_clock(
                clock=self._clock, type=about, payload=dict(payload), sequence=self._said,
                correlation_id=answers, source_client_type="daemon",
                protocol_version=self.protocol,
            )
        )  # fmt: skip
        self._news.set()
        if len(self._waiting) > MOST:
            self._end(SLOW)

    async def ask(
        self, what: str, payload: Mapping[str, Any] | None = None, *, within: float
    ) -> Mapping[str, Any]:
        if not self.open:
            return {}
        name = f"ask_{uuid4().hex}"
        question = _Question(MessageType(what), asyncio.get_running_loop().create_future())
        self._questions[name] = question
        try:
            self.say(what, payload or {}, answers=name)
            async with asyncio.timeout(within):
                return await question.answer
        except TimeoutError:
            logger.debug("%s did not answer %s", self.kind, what)
            return {}
        finally:
            del self._questions[name]

    def answer(self, name: str | None, payload: Mapping[str, Any]) -> bool:
        """Something came back under this name. Says whether this client was asked that."""

        question = self._questions.get(name or "")
        if question is None:
            return False
        if not question.answer.done():
            question.answer.set_result(payload)
        return True

    def close(self) -> None:
        """The client is gone. Whoever waits for an answer gets an empty one."""

        self.open = self.counts = False
        self._sending.cancel()
        for question in self._questions.values():
            if not question.answer.done():
                question.answer.set_result({})

    async def drained(self, within: float) -> None:
        """Wait until everything was sent, but not for long."""

        try:
            async with asyncio.timeout(within):
                while self._waiting and self.open:
                    await asyncio.sleep(0.005)
        except TimeoutError:
            pass

    async def _run(self) -> None:
        while True:
            await self._news.wait()
            self._news.clear()
            while self._waiting:
                message = self._waiting[0]
                try:
                    async with asyncio.timeout(PATIENCE):
                        await self._send(message)
                except TimeoutError:
                    self._end(SLOW)
                    return
                except Exception as error:
                    logger.debug("Nothing more can be sent to %s: %s", self.kind, error)
                    self._end(GONE)
                    return
                if self._waiting and self._waiting[0] is message:
                    self._waiting.popleft()

    def _end(self, why: str) -> None:
        if not self.open:
            return
        self.open, self.counts = False, why == GONE
        logger.info("The line to %s is cut: %s", self.kind, why)
        self._waiting.clear()
        cutting = asyncio.create_task(self._cut(why), name="cortex-cut")
        _CUTTING.add(cutting)
        cutting.add_done_callback(_CUTTING.discard)


_CUTTING: set[asyncio.Task[None]] = set()
"""Nobody waits for these, and without a name somewhere they could be gone at any time."""


__all__ = ["GONE", "LATEST", "SLOW", "Line", "Send"]

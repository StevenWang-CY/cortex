"""Where the desktop, browsers and editors connect to Cortex.

=================  =========================================================
:mod:`~.door`      Who may come in.
:mod:`~.line`      The line to one client: what is said, asked and answered.
:mod:`~.letters`   What a client may say, and who hears it.
=================  =========================================================

Here they are joined to a socket. The desktop may also run in the same process. It then
joins with a function instead of a socket, and is a client like any other.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections import deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from socket import socket as Door
from typing import Any

import websockets
from pydantic import ValidationError

from cortex.application.clock import SYSTEM_CLOCK, Clock
from cortex.libs.auth.greeting import address
from cortex.libs.ports.clients import Kind
from cortex.libs.schemas.protocol import CURRENT_PROTOCOL_VERSION
from cortex.libs.schemas.ws_message import Identify, WSMessage
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.libs.utils.hanging_up import hang_up
from cortex.services.api_gateway.door import (
    DEADLINE,
    NO_KEY,
    OURS,
    Answer,
    Refusal,
    Visitor,
    turn_pages_away,
)
from cortex.services.api_gateway.letters import Letters, Table
from cortex.services.api_gateway.line import Line
from cortex.services.api_gateway.request_ids import sanitize_correlation_id

logger = logging.getLogger(__name__)

BIGGEST = 4 * 1024 * 1024
"""Bytes of one message."""
MOST_UNREAD = 100
"""Messages of one client. With more of them, it has to wait."""
ALIVE = 60.0
"""Seconds between two questions whether a client is still there. If its program ends, the
system says so at once. This is for one that hangs."""
ANSWERS_WITHIN = 20.0
LETS_GO_WITHIN = 1.0
"""Seconds that a client has to say goodbye as well."""
_REPLACED = 1000
_CUT = 1011
_REMEMBERED = 512

Hear = Callable[[str, dict[str, Any], str | None], None]
"""Takes what is said to a client in this process: what about, what, and which question it
answers or asks."""


class WebSocketServer:
    """Knows who is connected. ``arrived`` is awaited whenever somebody has said who they
    are, also the second window of the same program, and ``gone`` is called when somebody
    has left."""

    def __init__(self, clock: Clock = SYSTEM_CLOCK) -> None:
        self._clock = clock
        self._lines: list[Line] = []
        self._letters = Letters({})
        self._arrived: Callable[[Line], Awaitable[None]] | None = None
        self._gone: Callable[[Line], None] | None = None
        self._server: Any = None
        self._since = SYSTEM_CLOCK.monotonic_ns()
        self._sockets: dict[Line, Any] = {}
        self._taking: set[asyncio.Task[None]] = set()

    def bind(
        self,
        table: Table,
        *,
        arrived: Callable[[Line], Awaitable[None]] | None = None,
        gone: Callable[[Line], None] | None = None,
    ) -> None:
        """Say who takes what comes in."""

        self._letters, self._arrived, self._gone = Letters(table), arrived, gone

    # -- who is there ------------------------------------------------------

    def connected(self, *kinds: Kind) -> Sequence[Line]:
        """Those that have said who they are, the latest one first."""

        there = [line for line in reversed(self._lines) if line.known and line.open]
        return [line for line in there if not kinds or line.kind in kinds]

    def say(self, what: str, payload: Mapping[str, Any], *kinds: Kind) -> None:
        """Say it to everybody, or to everybody of these kinds."""

        for line in self.connected(*kinds):
            line.say(what, payload)

    @property
    def is_running(self) -> bool:
        return self._server is not None

    # -- the sockets -------------------------------------------------------

    async def start(self, door: Door, since: int | None = None) -> None:
        """Let clients in at this door, which somebody else has opened. ``since`` is when, by the
        monotonic clock of the system: whoever has called after that has reached Cortex."""

        self._since = SYSTEM_CLOCK.monotonic_ns() if since is None else since
        self._server = await websockets.serve(
            self._serve,
            sock=door,
            origins=[None, *(re.compile(f"^{re.escape(ours)}.*$") for ours in OURS)],
            process_request=turn_pages_away,
            # Nothing leaves this Mac here. To press it together would cost work at both ends.
            compression=None,
            max_size=BIGGEST,
            ping_interval=ALIVE,
            ping_timeout=ANSWERS_WITHIN,
            close_timeout=LETS_GO_WITHIN,
        )

    async def stop(self) -> None:
        """Say what is still to be said, and end every connection."""

        await asyncio.gather(*(line.drained(0.5) for line in self._lines))
        await asyncio.gather(
            *(self._close(line, _REPLACED, "Cortex has ended") for line in list(self._lines))
        )
        for taking in list(self._taking):
            taking.cancel()
        await asyncio.gather(*self._taking, return_exceptions=True)
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    def listening_ms(self) -> int:
        """For how long nobody but Cortex can have picked up here. Whoever has called measures the
        same with a clock of their own, so this goes by the real one, also where time is played.
        And by one that stands still while the Mac sleeps, because theirs may do so too. Otherwise
        whoever keeps a call from before the start would only have to wait for a closed lid."""

        return (SYSTEM_CLOCK.monotonic_ns() - self._since) // 1_000_000

    async def ask_for_the_key_again(self) -> int:
        """There is another one. Whoever has come in with the old one is sent away, and comes back
        with that. Says how many they were."""

        there = list(self._sockets)
        await asyncio.gather(*(self._close(line, NO_KEY, "there is another key") for line in there))
        return len(there)

    async def _serve(self, socket: Any) -> None:
        """One connection, from the first message to the last."""

        try:
            line = await self._let_in(socket)
        except TimeoutError:
            logger.warning("Somebody connected and did not prove that they have the key")
            await hang_up(socket, 1008, "auth timeout", within=LETS_GO_WITHIN)
            return
        except Exception as error:
            logger.debug("Somebody was gone before they were let in: %s", error)
            return
        if line is None:
            return
        # What comes in is taken one after the other, but never by whoever reads it: one
        # message may need the answer to a question that is only read after it.
        inbox: asyncio.Queue[WSMessage | None] = asyncio.Queue(MOST_UNREAD)
        taking = asyncio.create_task(self._take(line, inbox), name="cortex-inbox")
        self._taking.add(taking)
        taking.add_done_callback(self._taking.discard)
        try:
            await self._read_all(socket, line, inbox)
        except Exception as error:
            logger.debug("The connection to %s has ended: %s", line.kind, error)
        finally:
            self._leave(line)
            # Whatever came before the end still counts: somebody may have pressed something.
            await inbox.put(None)

    async def _read_all(
        self, socket: Any, line: Line, inbox: asyncio.Queue[WSMessage | None]
    ) -> None:
        seen: deque[str] = deque(maxlen=_REMEMBERED)
        async for raw in socket:
            message = _read(raw, line.kind)
            if message is None or not line.counts:
                continue
            # A client that has just come back may say again what it said before.
            if (name := str(message.event_id)) in seen:
                continue
            seen.append(name)
            if not line.answer(message.correlation_id, message.payload):
                await inbox.put(message)

    async def _take(self, line: Line, inbox: asyncio.Queue[WSMessage | None]) -> None:
        while (message := await inbox.get()) is not None:
            try:
                await self._hear(line, message)
            except Exception:
                logger.exception("A message from %s was lost", line.kind)

    async def _let_in(self, socket: Any) -> Line | None:
        """Until both sides have proven that they know the key nothing else is said, and nothing
        else is heard."""

        host, port, *_ = socket.local_address
        visitor = Visitor(address(host, port), self.listening_ms, f"client_{id(socket)}")
        async with asyncio.timeout(DEADLINE):
            async for raw in socket:
                message = _read(raw, "somebody")
                if message is None:
                    continue
                answer = visitor.says(message.type, message.payload)
                if isinstance(answer, Answer):
                    await _tell(socket, self._clock, MessageType.AUTH_PROOF, answer.payload)
                elif isinstance(answer, Refusal):
                    if answer.payload is not None:
                        await _tell(socket, self._clock, MessageType.PROTOCOL_ERROR, answer.payload)
                    await hang_up(socket, answer.code, answer.reason, within=LETS_GO_WITHIN)
                    return None
                else:
                    return self._take_in(socket, answer.protocol)
        return None

    def _take_in(self, socket: Any, protocol: str) -> Line:
        async def send(message: WSMessage) -> None:
            await socket.send(message.to_json())

        async def cut(why: str) -> None:
            await hang_up(socket, _CUT, why, within=LETS_GO_WITHIN)

        line = Line(self._clock, send, cut, protocol)
        self._lines.append(line)
        self._sockets[line] = socket
        line.say(MessageType.AUTH_OK.value, {})
        return line

    async def _close(self, line: Line, code: int, reason: str) -> None:
        socket = self._sockets.get(line)
        self._leave(line)
        if socket is not None:
            await hang_up(socket, code, reason, within=LETS_GO_WITHIN)

    def _leave(self, line: Line) -> None:
        if line not in self._lines:
            return
        self._lines.remove(line)
        self._sockets.pop(line, None)
        line.close()
        if line.known:
            logger.info("%s has left", line.kind)
            if self._gone is not None:
                self._gone(line)

    # -- the same process --------------------------------------------------

    async def join(self, name: str, hear: Hear) -> Joined:
        """The desktop, if it runs in this process. ``hear`` is called for everything that
        is said to it, in the thread of this loop, and must not take long."""

        async def send(message: WSMessage) -> None:
            hear(str(message.type), message.payload, message.correlation_id)

        async def cut(why: str) -> None:
            logger.error("The desktop in this process was cut off: %s", why)
            self._leave(line)

        line = Line(self._clock, send, cut, CURRENT_PROTOCOL_VERSION)
        self._lines.append(line)
        await self._identify(line, Identify(client_type="desktop", client_instance_id=name))
        return Joined(self, line)

    # -- hearing -----------------------------------------------------------

    async def _hear(self, line: Line, message: WSMessage) -> None:
        """Take one message. Nothing that is wrong with it may end the connection."""

        about, payload = MessageType(message.type), message.payload
        name = sanitize_correlation_id(message.correlation_id)
        if about is MessageType.IDENTIFY:
            try:
                await self._identify(line, Identify.model_validate(payload))
            except ValidationError:
                logger.warning("A client has said who it is, and nobody knows such a client")
        elif not line.known and about is not MessageType.SHUTDOWN:
            logger.warning("Somebody said %s without saying who they are", about.value)
        elif not line.answer(name, payload):
            await self._letters.take(line, about, payload, name)

    async def _identify(self, line: Line, who: Identify) -> None:
        for other in list(self._lines):
            if other is not line and other.known and other.id == who.client_instance_id:
                # It has come back before anybody noticed that it was gone.
                await self._close(other, _REPLACED, "superseded by stable-instance reconnect")
        line.id, line.kind, line.known = who.client_instance_id, who.client_type, True
        line.program = who.program or ""
        logger.info("%s is there", line.kind)
        if self._arrived is not None:
            try:
                await self._arrived(line)
            except Exception:
                logger.exception("%s could not be told how things stand", line.kind)


class Joined:
    """The end of the line that the desktop holds, if it runs in this process."""

    def __init__(self, server: WebSocketServer, line: Line) -> None:
        self._server = server
        self._line = line

    async def say(
        self, what: str, payload: Mapping[str, Any], *, answers: str | None = None
    ) -> None:
        """Say something to Cortex. It has been taken when this returns."""

        message = WSMessage.from_clock(
            clock=SYSTEM_CLOCK, type=what, payload=dict(payload), correlation_id=answers
        )
        await self._server._hear(self._line, message)

    def leave(self) -> None:
        self._server._leave(self._line)


def _read(raw: str | bytes, who: str) -> WSMessage | None:
    try:
        return WSMessage.model_validate_json(raw)
    except ValidationError as error:
        mistakes = error.error_count()
    try:
        # A program cuts a title where it likes, also in the middle of a sign. JSON can say half of
        # one, and that costs nobody the rest of what was said.
        mended = json.dumps(json.loads(raw), ensure_ascii=False).encode("utf-8", "replace")
        return WSMessage.model_validate_json(mended)
    except ValueError:
        # Not what it said: that may name a page or a file.
        logger.warning("Nobody can read what %s said (%d mistakes)", who, mistakes)
        return None


async def _tell(socket: Any, clock: Clock, what: MessageType, payload: dict[str, Any]) -> None:
    message = WSMessage.from_clock(
        clock=clock, type=what, payload=payload, source_client_type="daemon"
    )
    with suppress(Exception):
        await socket.send(message.to_json())


__all__ = ["Hear", "Joined", "WebSocketServer"]

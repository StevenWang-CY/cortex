"""The way to the relay: how it is dialled, what a refusal means, and how long to wait then.

A relay is known by its host, and its port if that is not the usual one: ``relay.example.org``.
That is what a Mac signs, so it is also all that is written down. The way there is always
sealed, unless the relay runs on this very Mac.

What a refusal or a goodbye means is told by its number. Its words are for people, and some
of them come from a library.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import socket
import ssl
from collections.abc import Mapping
from ipaddress import ip_address
from typing import Any, Final, Literal
from urllib.request import getproxies, proxy_bypass

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import (
    ConnectionClosed,
    InvalidProxy,
    InvalidProxyMessage,
    InvalidProxyStatus,
    InvalidStatus,
    InvalidURI,
    WebSocketException,
)

from cortex.libs.utils.hanging_up import cut, hang_up
from cortex.link import wire

NAME: Final = "Cortex-Link/1"
"""What a Mac says it is. Some hosts turn away whoever comes with the name of a library."""
OPENS_WITHIN = 15.0
ASKS_EVERY, ANSWERS_WITHIN = 30.0, 90.0
"""Seconds. An answer waits its turn behind everything that is on its way."""
LETS_GO_WITHIN = 2.0
"""One kind of relay leaves it to the Mac to end the connection after its goodbye."""
LONGEST_WAIT = 60.0

CLOCK_WAS_SET: Final = 1012
"""A goodbye of the relay: it is back at once, and tells the right time."""
CUT: Final = 1006
"""There was no goodbye."""

Why = Literal[
    "no network", "no answer", "proxy", "not trusted", "no relay", "no room", "door key",
    "nobody there", "taken", "over",
]
"""``not trusted``: it cannot prove that it is what it is called. ``no relay``: something else is
there, or a relay that goes by another name. The last three are about a meeting: nobody waits
there, somebody else is there already, its time is over."""

_AT_A_MEETING: Mapping[int, Why] = {404: "nobody there", 409: "taken", 410: "over"}

_SILENCE = logging.getLogger("cortex.link.connection.library")
"""The library writes down what is said at the door, and the key to it is among that."""
_SILENCE.propagate = False
_SILENCE.setLevel(logging.CRITICAL + 1)
_SILENCE.addHandler(logging.NullHandler())


class Unreached(Exception):
    """There is no connection."""

    def __init__(self, why: Why) -> None:
        super().__init__(why)
        self.why: Why = why


class Line:
    """One open connection. Whoever has something to say does not wait for the network: it goes
    out in the order in which it was said, and nothing overtakes anything."""

    def __init__(self, connection: ClientConnection) -> None:
        self._connection = connection
        self._waiting: asyncio.Queue[Mapping[str, Any] | None] = asyncio.Queue()
        self._writing = asyncio.create_task(self._write(), name="cortex-link-says")
        self.goodbye = CUT
        """With which number the relay has ended it."""

    def say(self, letter: Mapping[str, Any]) -> None:
        """After the end of the connection nobody hears it, and nobody is told."""

        if not self._writing.done():
            self._waiting.put_nowait(letter)

    def say_goodbye(self) -> None:
        """Hang up once everything has gone out that was said before."""

        if not self._writing.done():
            self._waiting.put_nowait(None)

    async def hear(self) -> dict[str, Any] | None:
        """The next letter, or nothing once the connection is over. Raises ``wire.Malformed`` for
        what no relay would write."""

        try:
            said = await self._connection.recv()
        except ConnectionClosed as closed:
            self.goodbye = closed.rcvd.code if closed.rcvd is not None else CUT
            return None
        if isinstance(said, bytes):
            raise wire.Malformed("not text")
        return wire.unpack(said)

    async def end(self) -> None:
        """Hang up, whatever still waits to be said. If whoever does it is ended meanwhile it is over
        all the same: a connection that nobody holds goes on answering, and this Mac would seem to
        be there for as long as Cortex runs."""

        self._writing.cancel()
        try:
            await asyncio.gather(self._writing, return_exceptions=True)
            await hang_up(self._connection, within=LETS_GO_WITHIN)
        finally:
            cut(self._connection)

    def cut(self) -> None:
        """The same at once and without a goodbye, because nobody hears it any more."""

        self._writing.cancel()
        cut(self._connection)

    async def drained(self) -> None:
        """Wait until everything has gone out, or cannot any more."""

        going_out = asyncio.create_task(self._waiting.join())
        try:
            await asyncio.wait({going_out, self._writing}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            going_out.cancel()

    async def _write(self) -> None:
        try:
            while (letter := await self._waiting.get()) is not None:
                # Whoever takes nothing in all that time is not there. The library asks after them,
                # but where nobody reads that question does not go out either.
                async with asyncio.timeout(ANSWERS_WITHIN):
                    await self._connection.send(wire.pack(dict(letter)))
                self._waiting.task_done()
            await hang_up(self._connection, within=ANSWERS_WITHIN)
        except Exception:
            # The connection is over. The library has more than one way to say so, and some of
            # them are mistakes of its own. Whoever listens hears of it in a moment.
            cut(self._connection)


class _Dial(connect):
    """Nobody is sent on to another address: that would not be the relay these Macs know."""

    def process_redirect(self, exc: Exception) -> Exception:
        return exc


async def dial(
    relay: str, way: str, *, door: str | None = None, tls: ssl.SSLContext | None = None
) -> Line:
    """Open a connection, or raise :class:`Unreached`. ``door`` is the key of the relay; a guest at
    a meeting has none. ``tls`` is another judge of certificates than macOS."""

    import truststore

    here = is_here(relay)
    sealed: dict[str, Any] = (
        {} if here else {"ssl": tls or truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)}
    )
    try:
        connection = await _Dial(
            f"{'ws' if here else 'wss'}://{relay}{way}",
            additional_headers={} if door is None else {"Authorization": f"Bearer {door}"},
            user_agent_header=NAME, compression=None, max_size=wire.MAX_FRAME_CHARS, max_queue=4,
            open_timeout=OPENS_WITHIN, close_timeout=LETS_GO_WITHIN,
            ping_interval=ASKS_EVERY, ping_timeout=ANSWERS_WITHIN,
            proxy=None if here else _go_out_by(relay), logger=_SILENCE, **sealed,
        )  # fmt: skip
    except InvalidStatus as refused:
        raise Unreached(_meaning(refused.response.status_code, way)) from None
    except (InvalidProxy, InvalidProxyMessage, InvalidProxyStatus) as error:
        raise Unreached("proxy") from error
    except ssl.SSLCertVerificationError as error:
        raise Unreached("not trusted") from error
    except (ssl.SSLError, InvalidURI, ValueError) as error:
        raise Unreached("no relay") from error
    except (OSError, WebSocketException) as error:
        # A relay that dies in the middle of its greeting is among these.
        raise Unreached("no answer" if here or way_out() else "no network") from error
    return Line(connection)


def _meaning(status: int, way: str) -> Why:
    if status == 401:
        return "door key"
    if status in _AT_A_MEETING and way.startswith("/v1/meet/"):
        return _AT_A_MEETING[status]
    if status in (429, 503):
        return "no room"
    return "no answer" if status >= 500 else "no relay"


def _go_out_by(relay: str) -> str | None:
    """The proxy that this Mac is set up to use for this address, if it is one for the web. Many
    programs that offer one offer a SOCKS proxy beside it, which needs more than is here."""

    if proxy_bypass(relay):
        return None
    known = getproxies()
    for scheme in ("https", "all"):
        if known.get(scheme, "").startswith("http"):
            return known[scheme]
    if any(known.get(scheme) for scheme in ("socks", "all")):
        raise Unreached("proxy")
    return None


def is_here(relay: str) -> bool:
    """The relay runs on this very Mac, so nothing that is said to it leaves this Mac."""

    host = relay.rpartition(":")[0] if relay.rpartition(":")[2].isdigit() else relay
    if host == "localhost":
        return True
    with contextlib.suppress(ValueError):
        return ip_address(host.strip("[]")).is_loopback
    return False


def way_out() -> str:
    """The address under which this Mac is known on its present network, or nothing if it is on
    none. If it is another one than before, no connection has survived that. Nothing is sent to
    find out."""

    for family, somewhere in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        with contextlib.suppress(OSError), socket.socket(family, socket.SOCK_DGRAM) as probe:
            probe.connect((somewhere, 9))
            return str(probe.getsockname()[0])
    return ""


class Patience:
    """How many seconds to wait before the next try. It is left to chance, so that not everybody
    comes at once, between one second and twice as long as could have been the last time."""

    def __init__(self) -> None:
        self._most = 2.0

    def next(self) -> float:
        most, self._most = self._most, min(LONGEST_WAIT, self._most * 2)
        return random.uniform(1.0, most)

    def restore(self) -> None:
        """It has worked."""

        self._most = 2.0


__all__ = [
    "CLOCK_WAS_SET", "Line", "Patience", "Unreached", "Why", "dial", "is_here", "way_out",
]

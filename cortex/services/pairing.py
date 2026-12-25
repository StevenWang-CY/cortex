"""Two Macs that meet for the first time, joined to a socket.

:mod:`cortex.link.meeting` has the letters. Here they are carried: :class:`Invitation` is the
Mac that shows a code, and :class:`Visit` the one where it is typed in. Neither knows what
belongs to a link. They say who came, and hand over what they are given.
"""

from __future__ import annotations

import asyncio
import ssl
from collections.abc import Callable
from contextlib import suppress
from typing import Final, TypeVar

from cortex.application.threads import OneThread
from cortex.link import wire
from cortex.link.connection import Line, Unreached, dial
from cortex.link.envelope import Identity, SealBroken, new_code, show_code
from cortex.link.meeting import MEETING_MS, Admission, Arrival, Guest, Host
from cortex.link.shared import MacInfo

T = TypeVar("T")

_NOBODY_LEFT: Final = 1008
"""The relay's goodbye to somebody whose letter has no reader."""
_WOULD_SAY_SO: Final = 1.0
"""Seconds. If the other Mac is gone, the relay says so as soon as it has the letter."""


class Invitation:
    """A code on the screen, and a place at the relay where whoever knows it can come."""

    def __init__(self, line: Line, host: Host, code: str, until: int) -> None:
        self._line = line
        self._host = host
        self.code = show_code(code)
        self.until = until
        """Unix milliseconds."""
        self.arrival: Arrival | None = None
        """Who has come."""

    @classmethod
    async def open(
        cls, relay: str, door: str, now: int, *, tls: ssl.SSLContext | None = None
    ) -> Invitation:
        """Raises :class:`~cortex.link.connection.Unreached`."""

        code = new_code()
        host = await _hurried(lambda: Host(code))
        way = f"/v1/meet/{host.place.mailbox}?as=host"
        return cls(await dial(relay, way, door=door, tls=tls), host, code, now + MEETING_MS)

    async def somebody_comes(self) -> bool:
        """Wait for them. ``False`` if the time was over first, or the connection. So it is if this
        was no letter from somebody with the code: nobody can trust such a meeting any more."""

        with suppress(wire.Malformed, SealBroken, LookupError, TypeError, ValueError):
            if (letter := await self._line.hear()) is not None:
                self.arrival = self._host.read(letter)
        return self.arrival is not None

    async def is_over(self) -> None:
        """Wait until nothing more can come. Nobody has anything to say in between."""

        with suppress(wire.Malformed):
            while await self._line.hear() is not None:
                pass

    async def admit(self, admission: Admission) -> bool:
        """Hand over the keys. ``False`` if nobody was there any more to take them."""

        self._line.say(self._host.admit(admission))
        try:
            async with asyncio.timeout(_WOULD_SAY_SO):
                await self.is_over()
        except TimeoutError:
            await self._line.end()
            return True
        return self._line.goodbye != _NOBODY_LEFT

    async def end(self, *, declined: bool = False) -> None:
        """Nobody comes in with this code any more."""

        if declined and self.arrival is not None:
            self._line.say(self._host.decline())
            await self._line.drained()
        await self._line.end()


class Visit:
    """This Mac has the code of another one, and waits for its answer."""

    def __init__(self, line: Line, guest: Guest) -> None:
        self._line = line
        self._guest = guest

    @classmethod
    async def begin(
        cls, relay: str, code: str, info: MacInfo, *, tls: ssl.SSLContext | None = None
    ) -> Visit:
        """Say who this is. Raises ``ValueError`` for what is no code, and ``Unreached``."""

        guest = await _hurried(lambda: Guest(code, Identity.create(), info))
        line = await dial(relay, f"/v1/meet/{guest.place.mailbox}?as=guest", tls=tls)
        line.say(guest.introduce())
        return cls(line, guest)

    @property
    def identity(self) -> Identity:
        """Who this Mac will be, if it is let in."""

        return self._guest.identity

    async def answer(self) -> Admission:
        """Wait for the person at the other Mac. Raises ``meeting.Declined`` if they say no, and
        ``Unreached`` if there is no answer any more."""

        try:
            letter = await self._line.hear()
            if letter is None:
                raise Unreached("over" if self._line.goodbye == 1000 else "no answer")
            return self._guest.read(letter)
        except (wire.Malformed, SealBroken, LookupError, TypeError) as error:
            raise Unreached("no answer") from error
        finally:
            await self._line.end()

    async def end(self) -> None:
        await self._line.end()


async def _hurried(stretch: Callable[[], T]) -> T:
    """To stretch a code takes the processor about a second, and somebody looks at the screen for
    as long as that. So it is not done in one of the threads that let everything else go first."""

    thread = OneThread("cortex-code")
    try:
        return await asyncio.get_running_loop().run_in_executor(thread, stretch)
    finally:
        thread.shutdown()


__all__ = ["Invitation", "Visit"]

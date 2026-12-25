"""A browser at a Mac that is another process."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Self

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from cortex.application.clock import SystemClock
from cortex.tests.link.driver import until
from cortex.tests.process.macs import Mac
from cortex.tests.support.greeting import greets
from cortex.tests.support.programs import Browser, Tab
from cortex.tests.support.socket import Socket


class _ItsClock(SystemClock):
    """That of the Mac, as far as a program there can tell."""

    __slots__ = ("_mac",)

    def __init__(self, mac: Mac) -> None:
        object.__setattr__(self, "_mac", mac)

    def unix_ms(self) -> int:
        return super().unix_ms() + sum(self._mac.clock)

    def monotonic_ns(self) -> int:
        return super().monotonic_ns() + self._mac.clock[0] * 1_000_000


class FarBrowser(Browser):
    """The browser of ``support/programs.py``, with the real participant in it, at the socket of that
    Mac. Its tabs and its journal are on its disk: they are there again after it was killed, and what
    it had not said yet is not."""

    def __init__(self, mac: Mac, *tabs: Tab) -> None:
        super().__init__(_ItsClock(mac), *tabs)
        self._mac = mac
        self._line: ClientConnection | None = None
        self._met = False

    @property
    def is_up(self) -> bool:
        return self._line is not None

    async def comes(self, server: object = None) -> Self:
        """It dials, and is there once it has been told how things stand."""

        line = await connect(f"ws://127.0.0.1:{self._mac.ws_port}", proxy=None, max_size=None)
        await greets(line, self._mac.key)
        self._line, self.socket, self._met, before = line, Socket(self.hear), False, len(self.days)
        self._served = asyncio.create_task(self._serve(line, self.socket))
        self.say("IDENTIFY", client_type=self.kind, client_instance_id=self.name)
        await until(lambda: len(self.days) > before)
        return self

    async def _serve(self, line: ClientConnection, socket: Socket) -> None:
        async def say() -> None:
            async for raw in socket:
                await line.send(raw)

        saying = asyncio.create_task(say())
        try:
            async for raw in line:
                self.hear(json.loads(raw))
        except ConnectionClosed:
            pass
        finally:
            saying.cancel()
            await asyncio.gather(saying, return_exceptions=True)
            if self._line is line:
                self._line = None

    def hear(self, frame: dict[str, Any]) -> None:
        if not self._met:
            # The first word names the process of Cortex. What the last one had allowed is over.
            self._met = True
            self.participant.connected(frame["boot_id"])
        super().hear(frame)

    async def is_killed(self) -> None:
        line, self._line = self._line, None
        if line is not None:
            line.transport.abort()
        if self._served is not None:
            self._served.cancel()
            await asyncio.gather(self._served, return_exceptions=True)
        self.wake()

    async def goes(self) -> None:
        await self.is_killed()


__all__ = ["FarBrowser"]

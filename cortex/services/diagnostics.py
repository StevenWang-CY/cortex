"""How Cortex is doing, for whoever looks at Diagnostics.

What has happened is remembered for as long as Cortex runs, a hundred things at most, and
none of them names a page, a file or a person. It is told to nobody who has not asked: a
window says when somebody looks at the page, and when they do not any more.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
from typing import NoReturn

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.ports.clients import Client, Clients
from cortex.libs.schemas.realtime import Happened, StateUpdatePayload, StoreHealth
from cortex.libs.schemas.ws_message_types import MessageType

MOST = 100
EVERY = 5.0
"""Seconds. A window that hears nothing for twice as long knows that something is wrong."""


class Diagnostics:
    """``store`` says whether what Cortex remembers can be written down."""

    def __init__(self, clock: Clock, clients: Clients, store: Callable[[], StoreHealth]) -> None:
        self._clock = clock
        self._clients = clients
        self._store = store
        self._stored = True
        self._happened: deque[Happened] = deque(maxlen=MOST)
        self._windows: list[Client] = []
        self._news = asyncio.Event()

    def note(self, text: str) -> None:
        """This has happened just now."""

        self._happened.appendleft(Happened(at=self._clock.unix_ms(), text=text))
        self.changed()

    def forget_between(self, first: int, until: int) -> None:
        """What has happened between these two moments is nobody's business any more."""

        left = [one for one in self._happened if not first <= one.at < until]
        self._happened = deque(left, maxlen=MOST)
        self.changed()

    def changed(self) -> None:
        """Something of it is another now."""

        if self._windows:
            self._news.set()

    def watch(self, window: Client, *, on: bool) -> None:
        """Somebody looks at it in this window, or does not any more."""

        self._windows = [other for other in self._windows if other is not window]
        if on and window.open:
            self._windows.append(window)
            self._news.set()

    def gone(self, window: Client) -> None:
        self.watch(window, on=False)

    def now(self) -> StateUpdatePayload:
        store = self._store()
        if store.degraded is self._stored:
            self._stored = not store.degraded
            self.note(
                "What you do can be saved again." if self._stored
                else "What you do can’t be saved."
            )  # fmt: skip
        return StateUpdatePayload(
            store=store,
            connected_clients=sorted({client.kind for client in self._clients.connected()}),
            happened=list(self._happened),
        )

    async def run(self) -> NoReturn:
        while True:
            self._news.clear()
            if not self._windows:
                await self._news.wait()
                continue
            told = self.now().model_dump(mode="json")
            for window in self._windows:
                window.say(MessageType.STATE_UPDATE.value, told)
            self._news.clear()
            await look_again(EVERY, self._news)


__all__ = ["EVERY", "MOST", "Diagnostics"]

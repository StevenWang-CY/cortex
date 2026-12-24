"""The driver of the link that this Mac is in, for as long as there is one.

It may go at any moment, and there may be another one a moment later: a link ends, or begins, or its
keychain is unlocked. So nobody keeps the driver who does not own it. Everybody asks here, each time
anew.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, TypeVar

from cortex.application.clock import Clock
from cortex.link.driver import Driver, Shut
from cortex.link.outcome import Instant, Outcome
from cortex.link.shared import Shared

if TYPE_CHECKING:
    from cortex.link.node import Node

T = TypeVar("T")


class AtHand:
    """``driver`` is set by the service of the link and by nobody else, which holds the ``turn`` for
    that. Whoever holds it can count on it that nobody else writes the records meanwhile."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self.driver: Driver | None = None
        self.turn = asyncio.Lock()

    @property
    def node(self) -> Node | None:
        """There is none without a link, and none of a link whose keys nobody can get at."""

        return None if self.driver is None else self.driver.node

    @property
    def open_one(self) -> Driver:
        """Raises ``Shut`` if there is none."""

        if self.driver is None:
            raise Shut
        return self.driver

    @property
    def state(self) -> Shared:
        """What the Macs agree on, as far as this one knows."""

        return Shared() if self.driver is None else self.driver.state

    def now(self) -> Instant:
        return Instant(self._clock.unix_ms(), self._clock.continuous_ns() // 1_000_000)

    def look_now(self) -> None:
        """Somebody is back, a pause is over, or the clock was set."""

        if self.driver is not None:
            self.driver.look_now()

    async def use(
        self,
        with_it: Callable[[Node, Instant], tuple[T, Outcome]],
        without: Callable[[], Awaitable[T]],
    ) -> T:
        """Have the node do something, or whoever does it ``without`` one. That one holds the turn."""

        while True:
            if (driver := self.driver) is not None and driver.node is not None:
                with contextlib.suppress(Shut):
                    return await driver.act(with_it)
            async with self.turn:
                if self.node is None:
                    return await without()


__all__ = ["AtHand"]

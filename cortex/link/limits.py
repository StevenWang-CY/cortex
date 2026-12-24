"""The two limits of a person: how often Cortex may speak in an hour, and what it may spend in a day.

On a Mac by itself its :class:`~cortex.link.account.Account` keeps them, and nobody else has a say. In a
link the node does, with the share that this Mac has of each. In between lie the times in which there is
a link and no node, because the keychain is locked or Cortex has only just begun. Then the account goes on
with the share that there was, and what the others may have used meanwhile nobody here can know.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Final

from cortex.libs.ports.spending import NotKept, Spent, Verdict
from cortex.link.account import Account
from cortex.link.at_hand import AtHand
from cortex.link.driver import Shut
from cortex.link.outcome import Instant, Outcome
from cortex.link.shared import DAY_MS, HOUR_MS, INTERRUPTIONS, MONEY
from cortex.storage.database import StorageError

if TYPE_CHECKING:
    from cortex.link.node import Node

logger = logging.getLogger(__name__)

SPOKE: Final = "suggestion"
"""All that the others hear about why Cortex spoke. The rest stays on this Mac."""
_A_MOMENT: Final = 1.0
"""Seconds in which there is another node, if one can be made at all."""
_SHARE_COMES_WITHIN: Final = 3.0
"""Seconds. Whoever has just come to this Mac may press something before it has its share."""


class Limits:
    """The :class:`~cortex.libs.ports.spending.Spending` of this Mac, linked or not. ``connecting`` says
    whether it is just trying to reach the others."""

    def __init__(self, account: Account, at_hand: AtHand, connecting: Callable[[], bool]) -> None:
        self._account = account
        self._at_hand = at_hand
        self._connecting = connecting

    def choose(self, *, an_hour: int | None, micros: int | None) -> None:
        """What the person has chosen here. ``None`` is no limit. In a link the last word of any
        Mac goes before it."""

        self._account.limits = {INTERRUPTIONS: an_hour, MONEY: micros}

    # -- how often ---------------------------------------------------------------

    def may_speak(self) -> Verdict:
        if (node := self._at_hand.node) is not None:
            found = node.may_speak(self._at_hand.now())
            return Verdict(found.may, found.why)
        if self._waits_for_the_others:
            return Verdict(False, "out of touch")
        return self._account.may_speak()

    async def speak(self) -> Verdict:
        def with_it(node: Node, now: Instant) -> tuple[Verdict, Outcome]:
            found, out = node.speak(SPOKE, now)
            return Verdict(found.may, found.why), out

        async def without() -> Verdict:
            if self._waits_for_the_others:
                return Verdict(False, "out of touch")
            may = await self._account.take(INTERRUPTIONS, 1)
            return Verdict(may, "" if may else "enough")

        try:
            return await self._at_hand.use(with_it, without)
        except StorageError:
            return Verdict(False, "not kept")

    # -- how much ----------------------------------------------------------------

    def fits(self, micros: int) -> Verdict:
        node, driver = self._at_hand.node, self._at_hand.driver
        if node is not None:
            left = node.left(MONEY, self._at_hand.now())
        else:
            left = self._account.left(MONEY, its_share=self._waits_for_the_others)
        if max(1, micros) <= left:
            return Verdict(True)
        spent = self.spent()
        is_full = spent.limit is not None and spent.micros + max(1, micros) > spent.limit
        if driver is None or is_full:
            return Verdict(False, "enough")
        it_may_come = driver.is_up or self._connecting()
        return Verdict(False, "not yet" if it_may_come else "out of touch")

    async def reserve(self, micros: int) -> bool:
        if await self._take_of_its_share(micros):
            return True
        if self.fits(micros).why != "not yet":
            return False
        await self._until_it_fits(micros)
        return await self._take_of_its_share(micros)

    async def _until_it_fits(self, micros: int) -> None:
        """The share follows the person, and they are here now."""

        self._at_hand.look_now()
        with contextlib.suppress(Shut, TimeoutError):
            async with asyncio.timeout(_SHARE_COMES_WITHIN):
                await self._at_hand.open_one.until(
                    lambda node: max(1, micros) <= node.left(MONEY, self._at_hand.now())
                )

    async def _take_of_its_share(self, micros: int) -> bool:
        try:
            return await self._at_hand.use(
                lambda node, now: node.reserve(micros, now),
                lambda: self._account.take(
                    MONEY, max(1, micros), its_share=self._waits_for_the_others
                ),
            )
        except StorageError as error:
            raise NotKept from error

    async def settle(self, reserved: int, micros: int) -> None:
        driver = self._at_hand.driver
        if driver is not None and not driver.barred:
            # Only a node can tell the others what it has cost.
            with contextlib.suppress(Shut, TimeoutError):
                async with asyncio.timeout(_A_MOMENT):
                    await driver.until(lambda node: True)
        try:
            await self._at_hand.use(
                lambda node, now: (None, node.settle(reserved, micros, now)),
                lambda: self._account.correct(max(1, reserved), micros),
            )
        except StorageError as error:
            # What was set aside stays set aside, and that is the most it can have been.
            logger.warning("What something has cost was not written down: %s", type(error).__name__)

    async def take_over(self, micros: int) -> None:
        """An earlier version of Cortex has spent so much today. Raises ``StorageError``."""

        async with self._at_hand.turn:
            await self._account.correct(0, micros)

    def spent(self) -> Spent:
        """On all Macs together, as far as this one has heard."""

        here, limit = self._account.spent(), self._account.limits[MONEY]
        if not self._waits_for_the_others:
            return Spent(here, limit)
        state = self._at_hand.state
        everywhere = state.spent_since(self._at_hand.now().wall_ms - DAY_MS)
        if self._at_hand.node is None:
            # Some of what was spent here may not stand in there yet.
            everywhere = max(everywhere, here)
        shared = state.limits.get(MONEY)
        return Spent(everywhere, limit if shared is None else shared.value)

    def spent_here(self) -> dict[tuple[str, int], int]:
        """The money that this Mac has spent in the last 24 hours, by the hour, as the others would
        have heard of it."""

        if (node := self._at_hand.node) is None:
            return {}
        now, found = self._at_hand.now(), dict[tuple[str, int], int]()
        for micros, at in node.purses[MONEY].used:
            hour = (now.wall_ms - now.steady_ms + at) // HOUR_MS
            found[node.mac, hour] = found.get((node.mac, hour), 0) + micros
        return {hour: micros for hour, micros in found.items() if micros}

    @property
    def _waits_for_the_others(self) -> bool:
        """There are others whose word counts, although nobody here knows it now. That is not so
        for a copy of another Mac, or for one that has lost its keys: nobody will ever hear of
        these two."""

        driver = self._at_hand.driver
        return driver is not None and driver.barred not in ("copied", "lost")


__all__ = ["SPOKE", "Limits"]

"""The two limits, for as long as there is no node that keeps them.

That is always so on a Mac by itself, and for a while on a linked one whose keychain is locked. A
node writes down what was used in the same record, ``purses``, so that each goes on where the other
has stopped. Only one of them does so at a time: whoever calls this holds the turn, and has seen that
there is no node.

Nothing is changed here from memory. What stands on the disk is read first, for the last node may
have written it a moment ago.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final, TypeVar

from cortex.application.clock import Clock
from cortex.libs.ports.spending import Verdict
from cortex.link.purse import NO_LIMIT, Purse, elapsed, two_purses
from cortex.link.shared import INTERRUPTIONS, MONEY
from cortex.link.stamps import Instant
from cortex.storage.link_store import LinkStore

T = TypeVar("T")

MOST_FOR_ONE_REQUEST: Final = 550_000
"""Millionths of a dollar. The Mac in use keeps so much in hand, and no request costs more."""
RECORD: Final = "purses"


class Account:
    def __init__(self, store: LinkStore, clock: Clock) -> None:
        self.limits: dict[str, int | None] = {INTERRUPTIONS: 0, MONEY: 0}
        """What the person has chosen here. ``None`` is no limit. Until somebody has said what they
        are, nothing may be used."""
        self._store = store
        self._clock = clock
        self._purses = _purses()
        self._by_the_wall = False
        """Only the clock on the wall could say how long this Mac was off."""

    # -- reading ---------------------------------------------------------------

    def may_speak(self) -> Verdict:
        may = self.left(INTERRUPTIONS) >= 1
        return Verdict(may, "" if may else "enough")

    def left(self, name: str, *, its_share: bool = False) -> int:
        """What :meth:`take` would still give."""

        whole = None if its_share else self._whole(name)
        return self._purses[name].left(self._now().steady_ms, whole)

    def spent(self) -> int:
        """The money of the last 24 hours."""

        return self._purses[MONEY].recent(self._now().steady_ms)

    # -- using -----------------------------------------------------------------
    #
    # Each of these raises StorageError if it could not be written down. Then nothing was used.

    async def take(self, name: str, units: int, *, its_share: bool = False) -> bool:
        """``its_share``: of what all Macs have together, only what this one has in hand."""

        whole = None if its_share else self._whole(name)
        return await self._change(lambda purses, now: purses[name].spend(units, now, whole))

    async def correct(self, reserved: int, micros: int) -> None:
        """Replace what was set aside for something with what it has cost."""

        await self._change(lambda purses, now: purses[MONEY].correct(reserved, micros, now))

    async def _change(self, work: Callable[[dict[str, Purse], int], T]) -> T:
        self.take_up(*await self._store.load(RECORD))
        before = self.to_json()
        done = work(self._purses, self._now().steady_ms)
        try:
            await self._store.keep({RECORD: self.to_json()})
        except BaseException:
            self._remember(before)
            raise
        return done

    # -- the record --------------------------------------------------------------

    def take_up(self, kept: Mapping[str, Any], damaged: frozenset[str]) -> None:
        """Go by what stands on the disk. If that is damaged, nobody knows what was used, so all of
        it was."""

        self._purses, self._by_the_wall = _purses(), False
        if RECORD in damaged:
            self.count_all_as_used()
        elif kept.get(RECORD) is not None:
            self._remember(kept[RECORD])

    def _remember(self, record: Mapping[str, Any]) -> None:
        now, boot = self._now(), self._clock.machine_boot
        for name, purse in self._purses.items():
            purse.remember(record[name], elapsed(record, now, boot), now.steady_ms)
        self._by_the_wall = record["boot"] != boot or bool(record.get("by the wall"))

    def to_json(self) -> dict[str, Any]:
        now = self._now()
        return {
            "boot": self._clock.machine_boot, "wall": now.wall_ms, "steady": now.steady_ms,
            "by the wall": self._by_the_wall,
            **{name: purse.to_json(now.steady_ms) for name, purse in self._purses.items()},
        }  # fmt: skip

    def count_all_as_used(self) -> None:
        for name, purse in self._purses.items():
            purse.forget_everything(self.limits[name] or 0, self._now().steady_ms)

    # -- inside ------------------------------------------------------------------

    def _whole(self, name: str) -> int:
        limit = self.limits[name]
        return NO_LIMIT if limit is None else limit

    def _now(self) -> Instant:
        return Instant(self._clock.unix_ms(), self._clock.continuous_ns() // 1_000_000)


def _purses() -> dict[str, Purse]:
    return two_purses(request_ceiling=MOST_FOR_ONE_REQUEST)


__all__ = ["MOST_FOR_ONE_REQUEST", "RECORD", "Account"]

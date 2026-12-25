"""What the camera has seen of somebody at work, a word every five seconds, and what follows from it.

* They look at a screen or at none (:mod:`~.screens`). A glance aside is nothing. Whoever has looked
  elsewhere for a quarter of a minute is with something else, and ``looks_away`` hears of it.
* Every five minutes by the clock on the wall become one row: for how much of them somebody was there,
  for how much of that they looked at a screen, what all readings of the pulse say together, and the
  middle of those of the breathing. They are kept as long as the day itself, on this Mac alone.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from statistics import median

from cortex.application.clock import Clock
from cortex.services.camera import Lids, Seen, Value
from cortex.services.watching.screens import KEPT, Screens
from cortex.storage.database import StorageError
from cortex.storage.estimate_store import FOREVER
from cortex.storage.seen_store import SeenRow, SeenStore

logger = logging.getLogger(__name__)

FIVE_MS = 5 * 60_000
A_GLANCE = 3
"""So many words in a row, a quarter of a minute, and it was more than a glance aside."""
SOMEBODY = 0.2
"""If there was a face for so much of the time, there was somebody."""
LIDS = 60.0
"""Seconds for which the eyelids have to be told of, or five minutes say nothing about them."""
FRESH = 40.0
"""Seconds. What was read of the pulse longer ago is not that of now."""
MANY = 12
"""Fewer readings of the pulse say nothing together, and that is what a minute on battery has. Then one
that is sure counts, if another bears it out:"""
AGREES, LATELY = 8.0, 3
"""one that is no more than so many beats away, from one of so many five minutes before. Without that,
one in forty would be given a pulse where there is hardly any to be seen."""


@dataclass(frozen=True, slots=True)
class SeenNow:
    """What there is to say of this moment."""

    there: bool | None = None
    looks_away: bool | None = None
    """``None`` as long as nobody knows where the screens are."""
    pulse: float | None = None
    breathing: float | None = None


@dataclass(slots=True)
class _Five:
    start_ms: int
    looked: float = 0.0
    there: float = 0.0
    known: float = 0.0
    """Seconds for which it is known whether they looked at a screen,"""
    at_screen: float = 0.0
    """and those of them for which they did."""
    pulses: list[float] = field(default_factory=list)
    """Those that were sure,"""
    heard: list[Value] = field(default_factory=list)
    """and all of them, however unsure."""
    breaths: list[float] = field(default_factory=list)
    lids: Lids = Lids(0.0, 0.0)

    def row(self, pulse: float | None) -> SeenRow:
        """What nobody could see is ``None``."""

        return SeenRow(
            self.start_ms, max(1, round(self.looked)), _hundredths(self.there, self.looked),
            at_screen=_hundredths(self.at_screen, self.known) if self.known else None,
            pulse=None if pulse is None else round(10 * pulse),
            breathing=round(10 * median(self.breaths)) if self.breaths else None,
            eyes_closed=(
                round(1000 * self.lids.closed / self.lids.seconds) if self.lids.seconds >= LIDS else None
            ),
        )  # fmt: skip


class Sight:
    """``hands`` says how many seconds ago they used the pointer or the keys last."""

    def __init__(
        self,
        clock: Clock,
        rows: SeenStore,
        *,
        hands: Callable[[], float | None],
        looks_away: Callable[[bool], None],
    ) -> None:
        self._clock = clock
        self._rows = rows
        self._hands = hands
        self._looks_away = looks_away
        self._screens = Screens()
        self._at_work: deque[int] = deque(maxlen=KEPT)
        """When the moments were by which it is known where the screens stand."""
        self._aside = 0
        """So many words in a row they have looked at no screen."""
        self._five: _Five | None = None
        self._last: tuple[float, Seen] | None = None
        self._sure: deque[tuple[int, float]] = deque(maxlen=LATELY + 1)
        """What the sure readings said, by the five minutes that they are from."""
        self._pulse: tuple[float, float] | None = None
        self._breathing: tuple[float, float] | None = None
        """When it was read last, and what."""

    async def load(self) -> None:
        """What cannot be read any more is not known."""

        try:
            await self._rows.load()
        except StorageError as error:
            logger.warning("What the camera saw before cannot be read: %s", error)

    # -- questions ---------------------------------------------------------

    def between(self, start_ms: int, end_ms: int) -> list[SeenRow]:
        """The five minutes that begin in this time, without the last ones: they are not over."""

        return self._rows.between(start_ms, end_ms)

    def now(self) -> SeenNow:
        at = self._now()
        if self._last is None or at - self._last[0] > 3 * self._last[1].seconds:
            return SeenNow()
        there = None if (share := self._last[1].there) is None else share >= SOMEBODY
        if not there:
            return SeenNow(there)

        def fresh(read: tuple[float, float] | None) -> float | None:
            return None if read is None or at - read[0] > FRESH else read[1]

        return SeenNow(
            True, self._aside >= A_GLANCE if self._screens.known else None,
            fresh(self._pulse), fresh(self._breathing),
        )  # fmt: skip

    # -- what is seen ------------------------------------------------------

    def hear(self, seen: Seen) -> bool:
        """Take in a word, and say whether they looked at no screen meanwhile. If nobody can tell,
        that is not said either."""

        now, wall = self._now(), self._clock.unix_ms()
        self._last = now, seen
        five = self._five_at(wall)
        if seen.there is not None:
            five.looked += seen.seconds
            five.there += seen.seconds * seen.there
        looks_elsewhere = self._look_where(seen, five)
        if seen.lids is not None and not looks_elsewhere:
            # Of somebody who looks down at a phone nobody can say it that well.
            five.lids = Lids(five.lids.seconds + seen.lids.seconds, five.lids.closed + seen.lids.closed)
        if seen.heard is not None:
            five.heard.append(seen.heard)
        if seen.pulse is not None:
            self._pulse = now, seen.pulse.value
            five.pulses.append(seen.pulse.value)
        if seen.breathing is not None:
            self._breathing = now, seen.breathing.value
            five.breaths.append(seen.breathing.value)
        return looks_elsewhere

    def rest(self) -> None:
        """The camera was closed. It may open again within these five minutes, and then they go on."""

        self._write()
        self._last = self._pulse = self._breathing = None
        self._aside = 0
        self._looks_away(False)

    async def close(self) -> None:
        """Cortex ends. What there is of the last minutes is kept."""

        self._write()
        await self._rows.written()

    # -- forgetting --------------------------------------------------------

    async def begin_anew(self) -> None:
        """Forget all of it. The days stay as they are."""

        self._know_nothing()
        await self._rows.erase(0, FOREVER)

    async def forget_between(self, first: int, until: int) -> None:
        """What is known of now stays, unless some of it is from that time."""

        def is_from_then(start: int) -> bool:
            return first - FIVE_MS < start < until

        if self._five is not None and is_from_then(self._five.start_ms):
            self._five = None
        self._sure = deque((sure for sure in self._sure if not is_from_then(sure[0])), LATELY + 1)
        if any(first <= at < until for at in self._at_work):
            self._forget_the_screens()
        await self._rows.erase(first, until)

    async def forget_before(self, until: int) -> None:
        """What has been kept for long enough."""

        if self._rows.between(0, until):
            await self._rows.erase(0, until)

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """Hold still while every row is erased."""

        async with self._rows.erased():
            yield
        self._know_nothing()

    def _know_nothing(self) -> None:
        """Where the screens stand is learned anew, too."""

        self._five = None
        self._sure.clear()
        self._forget_the_screens()

    def _forget_the_screens(self) -> None:
        self._screens.forget()
        self._at_work.clear()

    # -- inside ------------------------------------------------------------

    def _look_where(self, seen: Seen, five: _Five) -> bool:
        """Whether they look elsewhere, as far as anybody can say that."""

        elsewhere: bool | None = None
        if seen.way is not None:
            hands = self._hands()
            if hands is not None and hands <= seen.seconds:
                self._screens.at_work(seen.way)
                self._at_work.append(self._clock.unix_ms())
                elsewhere = False if self._screens.known else None
            else:
                elsewhere = self._screens.is_elsewhere(seen.way)
        if elsewhere is not None:
            five.known += seen.seconds
            five.at_screen += 0.0 if elsewhere else seen.seconds
        self._aside = self._aside + 1 if elsewhere else 0
        self._looks_away(self._aside >= A_GLANCE)
        return bool(elsewhere)

    def _five_at(self, wall: int) -> _Five:
        start = wall // FIVE_MS * FIVE_MS
        if self._five is None or self._five.start_ms != start:
            self._write()
            self._five = _Five(start)
        return self._five

    def _write(self) -> None:
        """How the present five minutes stand."""

        five = self._five
        if five is not None and five.looked >= 1:
            self._rows.keep(five.row(self._pulse_of(five)))

    def _pulse_of(self, five: _Five) -> float | None:
        """One rate for all of them, or ``None`` if they do not say one."""

        while self._sure and self._sure[-1][0] >= five.start_ms:
            self._sure.pop()
        before = [rate for at, rate in self._sure if at >= five.start_ms - LATELY * FIVE_MS]
        rate = median(five.pulses) if five.pulses else None
        if rate is not None:
            self._sure.append((five.start_ms, rate))
        if len(five.heard) >= MANY:
            # It needs numpy, and that is there: whoever hears of a pulse has the camera open.
            from cortex.services.camera.minutes import of_five

            said = of_five(five.heard)
            return None if said is None else said.value
        is_borne_out = rate is not None and any(abs(rate - other) <= AGREES for other in before)
        return rate if is_borne_out else None

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


def _hundredths(part: float, whole: float) -> int:
    return min(100, round(100 * part / whole)) if whole else 0


__all__ = ["FIVE_MS", "SeenNow", "Sight"]

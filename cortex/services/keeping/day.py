"""When the person was at this Mac, and when Cortex spoke.

The day is drawn from this. A stay is written down while it lasts, so that a power cut
costs a few minutes of it. A day is kept as long as what is known of its sessions.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.ports.store import Shelf
from cortex.link.strokes import BREAK_MS, Strokes
from cortex.services.presentation.hours import day_of, next_morning
from cortex.services.presentation.words import MINUTE_MS, Calendar
from cortex.storage.database import StorageCorruptionError, StorageError

logger = logging.getLogger(__name__)

IN_USE = 10.0
"""Seconds between two looks at somebody who is there."""
AWAY = 30.0
"""The same once nobody has touched anything for a minute."""
KEEP_EVERY_MS = 5 * MINUTE_MS
AT_HAND = 8
"""Days that are drawn all the time: today and the week before."""

_NAME = "day:"


@dataclass(slots=True)
class Page:
    """One day."""

    stays: list[tuple[int, int]] = field(default_factory=list)
    marks: list[int] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {"stays": self.stays, "marks": self.marks}

    @classmethod
    def from_json(cls, kept: Mapping[str, Any]) -> Page:
        return cls([(start, end) for start, end in kept["stays"]], list(kept["marks"]))


class Day:
    """Looks whether somebody is there, and keeps what it saw.

    ``idle`` says for how many seconds nobody has touched this Mac, or ``None`` if nobody
    can be there. While ``paused`` says so, nobody is looked after. ``changed`` is called
    when the drawing is another one, and once a minute while somebody works. After
    ``keep_days`` a day is erased.
    """

    def __init__(
        self,
        shelf: Shelf,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        idle: Callable[[], float | None],
        paused: Callable[[], bool],
        changed: Callable[[], None],
        keep_days: int,
    ) -> None:
        self._keep_for = timedelta(days=keep_days)
        self._shelf = shelf
        self._clock = clock
        self._calendar = calendar
        self._idle = idle
        self._paused = paused
        self._changed = changed
        self._pages: dict[date, Page] = {}
        self._strokes = Strokes()
        self._told: tuple[int, int] | None = None
        """The stay as it was when everybody was told about it."""
        self._on_break = False
        self._unwritten: set[date] = set()
        self._written_at = 0
        self._written_stay: tuple[int, int] | None = None
        self._turn = asyncio.Lock()

    # -- reading -----------------------------------------------------------

    @property
    def stay(self) -> tuple[int, int] | None:
        """The stay that is not over yet: since when, and until when so far."""

        return self._strokes.current()

    def pages(self) -> dict[date, Page]:
        """Today and the week before it, with the stay that is not over yet."""

        days = {*self._pages, *self._day_of_stay()}
        return {day: self._page_with_stay(day) for day in sorted(days)}

    async def all(self) -> dict[date, Page]:
        """Everything there is."""

        return {**{day: page async for day, page in self._written()}, **self.pages()}

    # -- what happens ------------------------------------------------------

    def look(self) -> float:
        """Look once, unless Cortex is paused. Returns after how many seconds to come back."""

        if self._paused():
            self._stop()
            return AWAY
        now, idle = self._clock.unix_ms(), self._idle()
        if idle is None:
            self._stop()
            return AWAY
        for start, end in self._strokes.touched(now, round(idle * 1000)):
            if self.stay is None or self.stay[0] != start:
                self._add(start, end)
        self._tell(idle)
        return IN_USE if idle < 60.0 else AWAY

    def spoke(self) -> None:
        """Cortex said something at this moment."""

        now = self._clock.unix_ms()
        self._page(now).marks.append(now)
        self._written_at = 0
        self._changed()

    # -- on the disk -------------------------------------------------------

    async def load(self) -> None:
        """Take up the days at hand, and go on with a stay that ended just now."""

        today = self._current_day()
        async for day, page in self._written(since=today - timedelta(days=AT_HAND - 1)):
            self._pages[day] = page
        await self._leave_out(before=today - self._keep_for)
        now = self._clock.unix_ms()
        for page in self._pages.values():
            if page.stays and 0 <= now - page.stays[-1][1] < BREAK_MS and self.stay is None:
                self._strokes = Strokes(*page.stays.pop())

    async def take_over(self, stays: Iterable[tuple[int, int]]) -> None:
        """Draw days that were kept without a line. Each stay goes to the day on which it began,
        and ends with that day at the latest: nobody stayed for a whole weekend.

        Raises if they cannot be written down.
        """

        calendar, today = self._calendar(), self._current_day()
        older: dict[date, list[tuple[int, int]]] = {}
        for start, end in stays:
            day, end = day_of(start, calendar), min(end, next_morning(start, calendar))
            if end - start >= MINUTE_MS and day >= today - self._keep_for:
                older.setdefault(day, []).append((start, end))
        async with self._turn:
            kept = {day: page async for day, page in self._written()}
            for day, before in older.items():
                at_hand = today - day < timedelta(days=AT_HAND)
                page = (self._pages if at_hand else kept).get(day) or Page()
                page.stays = _joined([*before, *page.stays])
                if at_hand:
                    self._pages[day] = page
                    page = self._page_with_stay(day)
                await self._shelf.set_json(f"{_NAME}{day.isoformat()}", page.to_json())
        if older:
            self._changed()

    async def keep(self, *, now: bool = False) -> None:
        """Write down what is new, not more often than every few minutes unless asked to."""

        since = self._clock.unix_ms() - self._written_at
        if not (now or not 0 <= since < KEEP_EVERY_MS):
            return
        async with self._turn:
            self._written_at = self._clock.unix_ms()
            days = set(self._unwritten)
            if self.stay != self._written_stay:
                days |= self._day_of_stay()
            self._written_stay = self.stay
            self._unwritten.clear()
            for day in days:
                page = self._page_with_stay(day)
                if not (page.stays or page.marks):
                    continue
                try:
                    await self._shelf.set_json(f"{_NAME}{day.isoformat()}", page.to_json())
                except StorageError as error:
                    self._unwritten.add(day)
                    logger.warning("The day could not be written down: %s", error)
        first = self._current_day() - timedelta(days=AT_HAND - 1)
        for day in [day for day in self._pages if day < first and day not in self._unwritten]:
            del self._pages[day]

    async def close(self) -> None:
        self._stop()
        await self.keep(now=True)

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Write nothing while the days are erased, and then know nothing of them."""

        async with self._turn:
            yield
            self._pages.clear()
            self._unwritten.clear()
            self._strokes = Strokes()
        self._changed()

    # -- inside ------------------------------------------------------------

    def _stop(self) -> None:
        """Nobody is there any more, or nobody may look."""

        for start, end in self._strokes.stop():
            self._add(start, end)
        self._tell(None)

    def _add(self, start: int, end: int) -> None:
        """A stay is over."""

        self._page(start).stays.append((start, end))
        self._written_at = 0

    def _tell(self, idle: float | None) -> None:
        """Whether there is something new to draw: a beginning, an end, or a minute more."""

        stay, told = self.stay, self._told
        resting = stay is not None and idle is not None and idle * 1000 >= BREAK_MS
        grown = stay is not None and told is not None and stay[1] - told[1] >= MINUTE_MS
        another = (stay and stay[0]) != (told and told[0])
        if grown or another or resting != self._on_break:
            self._told, self._on_break = stay, resting
            self._changed()

    def _page(self, at: int) -> Page:
        day = day_of(at, self._calendar())
        self._unwritten.add(day)
        return self._pages.setdefault(day, Page())

    def _page_with_stay(self, day: date) -> Page:
        page = self._pages.get(day, Page())
        if self.stay is None or day_of(self.stay[0], self._calendar()) != day:
            return page
        return Page([*page.stays, self.stay], page.marks)

    def _day_of_stay(self) -> set[date]:
        return set() if self.stay is None else {day_of(self.stay[0], self._calendar())}

    def _current_day(self) -> date:
        return day_of(self._clock.unix_ms(), self._calendar())

    async def _written(self, since: date = date.min) -> AsyncIterator[tuple[date, Page]]:
        """The days on the disk. One that is damaged is left out."""

        try:
            for name in await self._shelf.keys(_NAME):
                if _day(name) < since:
                    continue
                try:
                    kept = await self._shelf.get_json(name)
                except StorageCorruptionError as error:
                    logger.warning("%s cannot be read: %s", name, error)
                    continue
                if kept is not None:
                    yield _day(name), Page.from_json(kept)
        except StorageError as error:
            logger.warning("The days before cannot be read: %s", error)

    async def _leave_out(self, before: date) -> None:
        try:
            for name in await self._shelf.keys(_NAME):
                if _day(name) < before:
                    await self._shelf.delete(name)
        except StorageError as error:
            logger.warning("Days from long ago are still there: %s", error)


def _joined(stays: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """In order, and none within another."""

    found: list[tuple[int, int]] = []
    for start, end in sorted(stays):
        if found and start <= found[-1][1]:
            found[-1] = found[-1][0], max(found[-1][1], end)
        else:
            found.append((start, end))
    return found


def _day(name: str) -> date:
    return date.fromisoformat(name.removeprefix(_NAME))


__all__ = ["AWAY", "IN_USE", "Day", "Page"]

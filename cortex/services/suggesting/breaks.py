"""When a break is offered, and whether it was taken.

The line of the day says how long somebody has worked. It ends with their last touch, goes on
from one of their Macs to the next, and is still there after a restart. Five minutes without
them are a break, wherever they were.

Whoever has asked to be told every so many minutes is told just that. Everybody else is offered
one now and then: after long work, not while they are deep in something, not shortly before they
stop anyway, and once a day.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import astuple, dataclass, replace
from datetime import date
from itertools import pairwise
from statistics import median
from typing import Any, Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.record import Record
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.hours import at_hour, day_of
from cortex.services.presentation.line import BREAK_MS, tidy, total, working_since
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS, Calendar

BREATHING = 5 * 60
"""Seconds for which the breathing screen is open."""
RESTED = 3 * 60.0
"""Seconds. Whoever has breathed along for so long has had a break."""
TEN_MINUTES = 10
"""So long one is offered, and so long it is quiet for somebody who takes it."""

LONG = 90 * MINUTE_MS
HARD = 50 * MINUTE_MS
"""After so much work one is offered to somebody for whom it is hard going."""
TOO_LONG = 150 * MINUTE_MS
"""And after so much also to somebody who is deep in something and has said nothing of the kind."""
AGAIN = 2 * HOUR_MS
"""A second one on the same day, if the first was taken, no sooner than this after it."""
BEFORE_THEY_STOP = 45 * MINUTE_MS
WORKED = HOUR_MS
"""A day with so much work is one that says when somebody stops."""
KNOWN, LATELY = 5, 10
"""So many such days it needs, and so many of the last ones count."""
MOST_OF, WANTED = 10, 3
"""If fewer than three of the last ten were taken, no more are offered."""


class Line(Protocol):
    """Of the day, on all Macs of this person."""

    def stays(self) -> Sequence[Stay]:
        """The latest, at least those of the last day and night."""

    async def every_stay(self) -> Sequence[Stay]:
        """All there are."""

    def spoke_elsewhere(self) -> Sequence[int]:
        """When Cortex has spoken at their other Macs lately, in Unix milliseconds."""


@dataclass(slots=True)
class Offer:
    """One that nobody had asked for. Times are Unix milliseconds."""

    at: int
    until: int = 0
    """Whoever gets up before then has taken it. ``0``: that is settled."""
    taken: bool = False


class Breaks:
    """Asked at every look whether one is due. What was offered is written down, and ``was_taken``
    hears of each that was taken."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        line: Line,
        chosen: Callable[[], Chosen],
        was_taken: Callable[[], Awaitable[None]],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._line = line
        self._chosen = chosen
        self._was_taken = was_taken
        self._record = Record(store, "breaks", self._to_json)
        self._offers: list[Offer] = []
        self._told = 0
        """When somebody was told last who has asked for it."""
        self._rested = 0
        """Until when they have breathed along last. The line may not show that."""
        self._stops: tuple[date, int | None] | None = None
        """The day for which it is known when they usually stop, in milliseconds of that day."""

    async def load(self) -> None:
        kept = await self._record.read()
        self._offers = [Offer(*offer) for offer in kept.get("offers", ())]
        self._told, self._rested = kept.get("told", 0), kept.get("rested", 0)

    # -- questions ---------------------------------------------------------

    @property
    def asked_for(self) -> bool:
        """They want to be told every so many minutes."""

        return self._chosen().offer_breaks == "every"

    @property
    def stopped(self) -> tuple[int, int] | None:
        """How many of how many were taken, if that is so few that none are offered any more."""

        now = self._clock.unix_ms()
        last = [offer for offer in self._offers if offer.taken or now > offer.until + BREAK_MS]
        taken = sum(offer.taken for offer in last)
        return (taken, len(last)) if len(last) == MOST_OF and taken < WANTED else None

    def worked(self) -> int:
        """Milliseconds of work since the last break. None while they are on one."""

        return self._worked_since(self._rested)

    async def due(self, *, deep: bool, hard: bool) -> bool:
        """Whether one is to be offered now. It is, for as long as this says so."""

        await self._look_back()
        wish, now = self._chosen(), self._clock.unix_ms()
        if wish.offer_breaks == "every":
            since = max(self._rested, self._told)
            return self._worked_since(since) >= wish.break_after_minutes * MINUTE_MS
        if wish.offer_breaks == "never" or self.stopped is not None:
            return False
        # Somebody who is stuck is with one thing as well. Their own word says which it is.
        enough = HARD if hard else TOO_LONG if deep else LONG
        return self.worked() >= enough and self._may_today(now) and not self._stops_soon(now)

    # -- what becomes of it ------------------------------------------------

    async def offered(self) -> None:
        now = self._clock.unix_ms()
        if self.asked_for:
            self._told = now
        else:
            self._offers = [*self._offers[1 - MOST_OF :], _offered(now)]
        await self._record.write()

    async def agreed(self) -> None:
        """They take ten minutes. It was a break once their hands have rested for five of them."""

        await self._is_open_until(self._clock.unix_ms() + TEN_MINUTES * MINUTE_MS)

    async def turned_down(self) -> None:
        """They want none. If they get up all the same, it was not because of this."""

        await self._is_open_until(0)

    async def breathed(self, seconds: float) -> None:
        """The breathing screen was open for so long."""

        if seconds >= RESTED:
            self._rested = self._clock.unix_ms()
            if self._offers and not self.asked_for:
                self._offers[-1].taken, self._offers[-1].until = True, 0
                await self._was_taken()
            await self._record.write()

    async def begin_anew(self) -> None:
        """They want to be offered some again, whatever became of those before."""

        self._offers.clear()
        await self._record.write()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of them."""

        async with self._record.held():
            yield
            self._offers.clear()
            self._told = self._rested = 0
            self._stops = None

    # -- inside ------------------------------------------------------------

    async def _is_open_until(self, moment: int) -> None:
        if self._offers and not self.asked_for:
            self._offers[-1].until = moment
            await self._record.write()

    async def _look_back(self) -> None:
        """Whether the last one was taken in the meantime. And once a day, when they stop."""

        now = self._clock.unix_ms()
        last = self._offers[-1] if self._offers else None
        if last is not None and last.until:
            last.taken = _was_away(last, self._line.stays(), now)
            if last.taken or now > last.until + BREAK_MS:
                last.until = 0
                await self._record.write()
            if last.taken:
                await self._was_taken()
        calendar, today = self._calendar(), day_of(now, self._calendar())
        if self._stops is None or self._stops[0] != today:
            self._stops = today, usual_end(await self._line.every_stay(), today, calendar)

    def _worked_since(self, moment: int) -> int:
        return _worked(self._line.stays(), moment, self._clock.unix_ms())

    def _may_today(self, now: int) -> bool:
        """One a day, wherever they are. After one that was taken there may be another."""

        calendar = self._calendar()
        today = day_of(now, calendar)
        offers = [offer for offer in self._offers if day_of(offer.at, calendar) == today]
        if not _leave_room(offers, now):
            return False
        said = [at for at in self._line.spoke_elsewhere() if at <= now]
        said = [at for at in said if day_of(at, calendar) == today]
        return _leave_room([*offers, *self._offered_elsewhere(said, now)], now)

    def _offered_elsewhere(self, said: Sequence[int], now: int) -> list[Offer]:
        """Another Mac tells when it spoke, and never what it said. After such long work it may well
        have been this, and nobody wants to hear it again at the next Mac."""

        stays = self._line.stays() if said else ()
        offers = [_offered(at) for at in said if _worked(stays, 0, at) >= LONG]
        for offer in offers:
            offer.taken = _was_away(offer, stays, now)
        return offers

    def _stops_soon(self, now: int) -> bool:
        usually = self._stops[1] if self._stops is not None else None
        if usually is None:
            return False
        midnight = at_hour(day_of(now, self._calendar()), 0, self._calendar())
        return abs(now - midnight - usually) < BEFORE_THEY_STOP

    def _to_json(self) -> dict[str, Any]:
        return {
            "offers": [astuple(offer) for offer in self._offers],
            "told": self._told, "rested": self._rested,
        }  # fmt: skip


def _offered(at: int) -> Offer:
    """Whoever gets up without a word has taken it too, also a little after the card has gone."""

    return Offer(at, until=at + 2 * TEN_MINUTES * MINUTE_MS)


def _leave_room(offers: Sequence[Offer], now: int) -> bool:
    """For one more on the same day."""

    if len(offers) != 1:
        return not offers
    return offers[0].taken and now - offers[0].at >= AGAIN


def _worked(stays: Iterable[Stay], since: int, until: int) -> int:
    """Milliseconds of work between two moments, as far as it comes after the last break. None if
    they were on one then."""

    there = tidy(
        replace(stay, end=min(stay.end, until)) for stay in stays if stay.start <= until
    )
    if not there or until - there[-1].end >= BREAK_MS:
        return 0
    since = max(working_since(there), since if since <= until else 0)
    return total(
        replace(stay, start=max(stay.start, since)) for stay in there if stay.end > since
    )


def _was_away(offer: Offer, stays: Iterable[Stay], now: int) -> bool:
    """For five minutes, beginning while it was open."""

    there = [(offer.at, offer.at)]
    there += [(stay.start, stay.end) for stay in tidy(stays) if stay.end > offer.at]
    there.append((now, 0))
    return any(
        before[1] <= offer.until and after[0] - before[1] >= BREAK_MS
        for before, after in pairwise(there)
    )


def usual_end(stays: Sequence[Stay], today: date, calendar: Calendar) -> int | None:
    """When somebody usually stops working, in milliseconds after midnight of that day: the middle
    of the last ten days with an hour of work. ``None`` if there are not five of them."""

    days: dict[date, list[Stay]] = {}
    for stay in tidy(stays):
        days.setdefault(day_of(stay.start, calendar), []).append(stay)
    ends = [
        parts[-1].end - at_hour(day, 0, calendar)
        for day, parts in sorted(days.items())
        if day < today and total(parts) >= WORKED
    ]
    return round(median(ends[-LATELY:])) if len(ends) >= KNOWN else None


__all__ = ["BREATHING", "TEN_MINUTES", "Breaks", "Line", "Offer", "usual_end"]

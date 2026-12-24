"""What the last weeks have in common, and what somebody does about it.

Once a week the estimate is asked in which two hours of the day they are deepest. For most people
there is no answer, and then nothing is told. If there is one, it stands above the days, and they
can have these hours kept quiet. After three weeks of that it is looked up whether it has helped.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from statistics import fmean
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.libs.schemas.settings import Weekday
from cortex.libs.schemas.views import Finding, FindingAct
from cortex.services.estimate import Estimate
from cortex.services.estimate.weeks import AT_LEAST, DAYS, ELSEWHERE, FIVE, HERE, by_day, deeper
from cortex.services.keeping.record import Record
from cortex.services.keeping.week import DAYS as WEEKDAYS
from cortex.services.keeping.week import Week, week_of
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.findings import DeepestHours, tell_hours
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.line import tidy, total
from cortex.services.presentation.words import HOUR_MS, Calendar

logger = logging.getLogger(__name__)

DAY_MS = 24 * HOUR_MS
CLOSED_FOR = 28 * DAY_MS
"""Whoever has put it away does not hear of it for so long."""
TRIED = 15
"""Working days after which it can be said whether quiet has helped."""
LATELY = 28 * DAY_MS
OFTEN = 2
"""A weekday with an hour of work on two of the last four is one on which they work."""
WORKED = HOUR_MS
_FROM_MONDAY_TO_FRIDAY = WEEKDAYS[:5]

Hours = dict[Weekday, list[int]]
"""Hours of each day, counted from 0 to 23."""


@dataclass(slots=True)
class _Kept:
    """These hours are quiet, because somebody wanted them to be."""

    hours: DeepestHours
    since: int
    on: list[Weekday]
    added: Hours
    """What was not quiet before. Only that is taken back."""
    judged: bool = False
    """It was looked up whether it has helped."""


class Findings:
    """``wanted`` is whether there is an estimate. ``week`` are the quiet hours as they are set,
    and ``set_week`` sets others. ``stays`` tells the whole line of the person's days."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        estimate: Estimate,
        wanted: Callable[[], bool],
        week: Callable[[], Week],
        set_week: Callable[[Week], Awaitable[object]],
        stays: Callable[[], Awaitable[Sequence[Stay]]],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._estimate = estimate
        self._wanted = wanted
        self._week = week
        self._set_week = set_week
        self._stays = stays
        self._record = Record(store, "findings", self._to_json)
        self._asked = ""
        """The Monday for which the estimate was asked last."""
        self._found: DeepestHours | None = None
        self._kept: _Kept | None = None
        self._closed = 0
        """When somebody put it away last."""

    async def load(self) -> None:
        kept = await self._record.read()
        self._asked, self._closed = kept.get("asked", ""), kept.get("closed", 0)
        found, quiet = kept.get("found"), kept.get("kept")
        self._found = DeepestHours(**found) if found else None
        if quiet:
            self._kept = _Kept(**{**quiet, "hours": DeepestHours(**quiet["hours"])})

    # -- questions ---------------------------------------------------------

    def told(self) -> Finding | None:
        """The one thing there is to tell, in words."""

        now = self._clock.unix_ms()
        hours = self._kept.hours if self._kept is not None else self._found
        if hours is None or not self._wanted() or 0 <= now - self._closed < CLOSED_FOR:
            return None
        return tell_hours(hours, self._calendar())

    @property
    def quiet(self) -> tuple[int, int] | None:
        """The two hours that are quiet because of this, also once it is told no more."""

        return None if self._kept is None else (self._kept.hours.first, self._kept.hours.last)

    # -- time --------------------------------------------------------------

    async def look(self) -> bool:
        """Comes with every look, and has something to do at the first one of a week. Says
        whether there may be something else to tell."""

        today = self._today()
        monday = (today - timedelta(days=today.weekday())).isoformat()
        if not self._wanted() or monday == self._asked:
            return False
        self._asked, zone = monday, self._calendar().zone
        if self._kept is None:
            hours = self._estimate.deepest_hours(zone)
            self._found = None
            if hours is not None:
                self._found = DeepestHours(hours.first, hours.last, hours.on, hours.of)
        elif not self._kept.judged:
            self._judge(self._kept, today)
        await self._record.write()
        return True

    # -- presses -----------------------------------------------------------

    async def press(self, act: FindingAct) -> None:
        """What was found by now may be something else. Then nobody has agreed to that."""

        hours = self._kept.hours if self._kept is not None else self._found
        if hours is None or _hours_of(act.id) != _hours_of(tell_hours(hours, self._calendar()).id):
            return
        if act.act == "close":
            self._closed = self._clock.unix_ms()
        elif act.act == "keep" and self._kept is None:
            await self._keep(hours)
        elif act.act == "let_go" and self._kept is not None:
            await self._let_go(self._kept)
        await self._record.write()

    async def week_changed(self) -> None:
        """Somebody has set other quiet hours. If none of these are among them, nothing is kept
        any more."""

        kept, week = self._kept, _hours(self._week())
        if kept is None:
            return
        these = range(kept.hours.first, kept.hours.last)
        if not any(hour in week.get(day, ()) for day in kept.on for hour in these):
            self._end()
            await self._record.write()

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        """Hold still while everything is erased, and then know nothing of it. Hours that are quiet
        stay so: they are set like any other, and can be seen where those are."""

        async with self._record.held():
            yield
            self._asked, self._found, self._kept, self._closed = "", None, None, 0

    async def begin_anew(self) -> None:
        """The same, and somebody has to write that down."""

        async with self.forget():
            pass
        await self._record.write()

    # -- inside ------------------------------------------------------------

    async def _keep(self, hours: DeepestHours) -> None:
        week, days = _hours(self._week()), await self._working_days()
        these = range(hours.first, hours.last)
        added = {day: [hour for hour in these if hour not in week.get(day, ())] for day in days}
        await self._set_week(_week({day: [*week.get(day, ()), *added.get(day, ())] for day in WEEKDAYS}))
        self._found = None
        self._kept = _Kept(replace(hours, state="kept"), self._clock.unix_ms(), days, added)

    async def _let_go(self, kept: _Kept) -> None:
        """Take exactly these hours back, as far as they are still there."""

        self._end()
        week = _hours(self._week())
        await self._set_week(
            _week({day: [h for h in week.get(day, ()) if h not in kept.added.get(day, ())] for day in WEEKDAYS})
        )

    def _end(self) -> None:
        self._kept = self._found = None
        self._closed = self._clock.unix_ms()

    async def _working_days(self) -> list[Weekday]:
        """The days of the week on which they work, or else those on which most people do."""

        calendar, since = self._calendar(), self._clock.unix_ms() - LATELY
        days: dict[date, list[Stay]] = {}
        for stay in tidy(await self._stays()):
            if stay.start >= since:
                days.setdefault(day_of(stay.start, calendar), []).append(stay)
        worked = [WEEKDAYS[day.weekday()] for day, stays in days.items() if total(stays) >= WORKED]
        return [day for day in WEEKDAYS if worked.count(day) >= OFTEN] or list(_FROM_MONDAY_TO_FRIDAY)

    def _judge(self, kept: _Kept, today: date) -> None:
        """Whether these hours are deeper than before, by the measure by which they were found:
        against the rest of the same day."""

        zone = self._calendar().zone
        fives = self._estimate.day(0, self._clock.unix_ms()).fives
        days = by_day(((five.start_ms, five.undivided) for five in fives if not five.aside), zone)
        at_work = [day for day in sorted(days) if FIVE * len(days[day]) >= HERE + ELSEWHERE]
        began = day_of(kept.since, self._calendar())
        since = [day for day in at_work if began <= day < today]
        if len(since) < TRIED:
            return
        before = [deeper(days[day], kept.hours.first) for day in at_work if day < began][-DAYS:]
        after = [more for day in since if (more := deeper(days[day], kept.hours.first)) is not None]
        known = [more for more in before if more is not None]
        if len(after) < AT_LEAST or not known:
            return
        kept.judged = True
        if fmean(after) <= fmean(known):
            kept.hours = replace(kept.hours, state="no better")

    def _today(self) -> date:
        return day_of(self._clock.unix_ms(), self._calendar())

    def _to_json(self) -> dict[str, Any]:
        return {
            "asked": self._asked, "closed": self._closed,
            "found": asdict(self._found) if self._found is not None else None,
            "kept": asdict(self._kept) if self._kept is not None else None,
        }  # fmt: skip


def _hours_of(name: str) -> str:
    """Of ``hours:9-11:kept`` whatever stays the same when somebody presses."""

    return name.rpartition(":")[0]


def _hours(week: Week) -> dict[Weekday, list[int]]:
    return {day: [hour for first, last in spans for hour in range(first, last)] for day, spans in week.items()}


def _week(hours: Hours) -> Week:
    return week_of({day: [(hour, hour + 1) for hour in sorted(there)] for day, there in hours.items()})


__all__ = ["Findings"]

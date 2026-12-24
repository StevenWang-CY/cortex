"""When somebody worked last on the goal that they have now.

People remember what they did before as shorter than it was. So whoever takes up a goal again is
told of the last earlier day with it, and for how long that was. Only what was done on this Mac is
known here.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Coroutine
from datetime import date
from typing import Any

from cortex.application.clock import Clock
from cortex.libs.schemas.session_report import SessionReport
from cortex.link.shared import DAY_MS, goal_key
from cortex.services.keeping.sessions import Archive
from cortex.services.presentation.facts import Stretch
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of
from cortex.services.presentation.words import MINUTE_MS, Calendar
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

AT_LEAST = 10 * MINUTE_MS
ALIKE = 0.6
"""So much of what they call it today was in its name before, and it is the same goal."""
WEEKS = 13
"""So far back somebody looks."""
_SAY_LITTLE = frozenset(
    "a an and at by for from in into my of on or our that the this to with".split()
)
"""Words that two goals may well have in common."""


def has_the_same_name(now: str, before: str) -> bool:
    return goal_key(now) == goal_key(before)


def is_the_same_goal(now: str, before: str) -> bool:
    """"Write chapter two" goes on with "write the chapter". But "write the parser" does not go on
    with "test the parser"."""

    these, those = _words(now), _words(before)
    alike = bool(these) and len(these & those) >= ALIKE * len(these)
    return alike or has_the_same_name(now, before)


def _words(title: str) -> set[str]:
    return {word for run in goal_key(title).split() for word in _parts(run)} - _SAY_LITTLE


def _parts(run: str) -> list[str]:
    """Chinese and Japanese are read letter by letter, everything else by the word."""

    return list(run) if any("\u3040" <= letter <= "\u9fff" for letter in run) else re.findall(r"\w+", run)


class LastOnIt:
    """Looks it up once for each goal and day, beside everything else. ``changed`` is called when
    it has found something."""

    def __init__(
        self,
        archive: Archive,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
        changed: Callable[[], None],
    ) -> None:
        self._archive = archive
        self._clock = clock
        self._calendar = calendar
        self._spawn = spawn
        self._changed = changed
        self._asked: tuple[str, date] | None = None
        self._found: Stretch | None = None

    def of(self, goal: str) -> Stretch | None:
        """What is known of it. The first time that is nothing, and somebody goes and looks."""

        asked = goal_key(goal), day_of(self._clock.unix_ms(), self._calendar())
        if asked != self._asked:
            self._asked, self._found = asked, None
            if goal:
                self._spawn(self._look(goal, asked), "cortex-goal-before")
        return self._found

    def forget(self) -> None:
        self._asked = self._found = None

    async def _look(self, goal: str, asked: tuple[str, date]) -> None:
        calendar = self._calendar()
        until = at_hour(asked[1], NIGHT_ENDS, calendar)
        for _ in range(WEEKS):
            since = until - 7 * DAY_MS
            try:
                reports = (await self._archive.between(since, until)).reports
            except StorageError as error:
                logger.warning("Nobody can say when somebody was on this goal before: %s", error)
                return
            found = _last(goal, reports, calendar)
            if self._asked != asked:
                return
            if found is not None:
                self._found = found
                self._changed()
                return
            until = since


def _last(goal: str, reports: tuple[SessionReport, ...], calendar: Calendar) -> Stretch | None:
    """The last of these days with enough of it: how long it was, and until when. A goal of just
    this name is it before any that is only called much the same."""

    for is_it in (has_the_same_name, is_the_same_goal):
        days: dict[date, list[tuple[int, int]]] = {}
        for report in reports:
            if report.goal_title and is_it(goal, report.goal_title):
                start, end = (
                    round(at.timestamp() * 1000) for at in (report.start_time, report.end_time)
                )
                days.setdefault(day_of(start, calendar), []).append((start, end))
        for day in sorted(days, reverse=True):
            worked, until = sum(end - start for start, end in days[day]), max(end for _, end in days[day])
            if worked >= AT_LEAST:
                return Stretch(until - worked, until)
    return None


__all__ = ["LastOnIt", "is_the_same_goal"]

"""When somebody was on the goal that they have now, before they named it.

People remember what they did before as shorter than it was. So whoever takes up a goal again is
told of the last day with it, which may be this one, and for how long that was. Only what was done
on this Mac is known here.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Coroutine, Iterable, Sequence
from datetime import date
from typing import Any

from cortex.libs.schemas.session_report import SessionReport
from cortex.link.shared import DAY_MS, goal_key
from cortex.services.noticing.about import is_the_same_goal
from cortex.services.presentation.facts import Stay, Stretch
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.line import total, without
from cortex.services.presentation.words import MINUTE_MS, Calendar
from cortex.storage.database import StorageError

logger = logging.getLogger(__name__)

AT_LEAST = 10 * MINUTE_MS
WEEKS = 13
"""So far back somebody looks."""


class LastOnIt:
    """Looks it up once for each goal, beside everything else. ``sessions`` are those that began
    between two moments, and ``asides`` the time in between that went to films, chat and the like.
    ``changed`` is called when something was found."""

    def __init__(
        self,
        sessions: Callable[[int, int], Awaitable[Sequence[SessionReport]]],
        asides: Callable[[int, int], Sequence[Stretch]],
        calendar: Callable[[], Calendar],
        *,
        spawn: Callable[[Coroutine[Any, Any, object], str], object],
        changed: Callable[[], None],
    ) -> None:
        self._sessions = sessions
        self._asides = asides
        self._calendar = calendar
        self._spawn = spawn
        self._changed = changed
        self._asked: tuple[str, int] | None = None
        self._found: Stretch | None = None

    def of(self, goal: str, since: int) -> Stretch | None:
        """What is known of the time before ``since``. The first time that is nothing, and somebody
        goes and looks."""

        asked = goal_key(goal), since
        if asked != self._asked:
            self._asked, self._found = asked, None
            if goal:
                self._spawn(self._look(goal, asked), "cortex-goal-before")
        return self._found

    def forget(self) -> None:
        self._asked = self._found = None

    async def _look(self, goal: str, asked: tuple[str, int]) -> None:
        until = since = asked[1]
        for _ in range(WEEKS):
            start = until - 7 * DAY_MS
            try:
                reports = await self._sessions(start, until)
            except StorageError as error:
                logger.warning("Nobody can say when somebody was on this goal before: %s", error)
                return
            if self._asked != asked:
                return
            if (found := self._last(goal, reports, since)) is not None:
                self._found = found
                self._changed()
                return
            until = start

    def _last(self, goal: str, reports: Iterable[SessionReport], since: int) -> Stretch | None:
        """The last of these days with enough of it: how long it was, and until when."""

        days: dict[date, list[Stay]] = {}
        for report in reports:
            if report.goal_title and is_the_same_goal(goal, report.goal_title):
                start, end = (round(at.timestamp() * 1000) for at in (report.start_time, report.end_time))
                on_it = without([Stay("", start, min(end, since))], self._asides(start, end))
                days.setdefault(day_of(start, self._calendar()), []).extend(on_it)
        for day in sorted(days, reverse=True):
            if (worked := total(days[day])) >= AT_LEAST:
                until = max(stay.end for stay in days[day])
                return Stretch(until - worked, until)
        return None


__all__ = ["LastOnIt"]

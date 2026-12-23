"""The document of the day: composed here, once for all surfaces.

Everybody who keeps something the day is made of says when it has changed. The document
is then composed anew and told to every surface, and once a minute while somebody works.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import date
from typing import NoReturn, Protocol

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.schemas.views import DaysView, DayView, PickUp
from cortex.services.keeping.day import AWAY, Day, Page
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.quiet import Quiet
from cortex.services.presentation.day import compose_day, compose_days
from cortex.services.presentation.facts import Facts, MacLane, Stay
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.words import MINUTE_MS, Calendar

logger = logging.getLogger(__name__)

HERE = MacLane(id="here", label="This Mac", here=True)


class Pages(Protocol):
    """Who knows which rows can be picked up here."""

    def __call__(self, now: int) -> tuple[PickUp, ...]: ...


class Today:
    """Tells everybody how the day looks. ``say`` hands the document to every surface.

    ``watched`` says whether others can see this screen. Then the words are left out. That
    is asked for every document, and at every look, also while Cortex is paused: it is about
    the Mac, not about the person. ``onlookers`` is called when some have come or gone.
    """

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        day: Day,
        goals: Goals,
        quiet: Quiet,
        rows: Pages,
        watched: Callable[[], bool],
        onlookers: Callable[[], None],
        say: Callable[[DayView], None],
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._day = day
        self._goals = goals
        self._quiet = quiet
        self._rows = rows
        self.watched = watched
        self._onlookers = onlookers
        self._say = say
        self._rev = 0
        self._last: DayView | None = None
        """What everybody knows who is there."""
        self._apart = False
        """Somebody has been told something else meanwhile."""
        self._hidden = False
        """The words were left out of the last document."""
        self._as_of: date | None = None
        """The day on which the last document was made."""
        self._due = False
        self._news = asyncio.Event()

    # -- documents ---------------------------------------------------------

    def view(self) -> DayView:
        """How the day looks at this moment, for one who has just come. Whatever the others
        have still to hear, they hear all the same."""

        view = self._compose()
        if self._last is None:
            self._last = view
        self._apart = self._apart or not _same(self._last, view)
        return view

    async def past(self, before: str | None) -> DaysView:
        """Fourteen days, those before a date if one is given."""

        facts = self._facts(await self._day.all())
        return await asyncio.to_thread(compose_days, facts, self._calendar(), before=before)

    def _compose(self) -> DayView:
        # A surface ignores what is older than what it has, also after a restart of Cortex.
        self._rev = max(self._rev + 1, self._clock.unix_ms())
        return compose_day(self._facts(self._day.pages()), self._calendar(), rev=self._rev)

    def _facts(self, pages: Mapping[date, Page]) -> Facts:
        now, goal = self._clock.unix_ms(), self._goals.current
        held, self._hidden = self._quiet.now, self.watched()
        self._as_of = day_of(now, self._calendar())
        days = list(pages.values())
        return Facts(
            now=now,
            macs=(HERE,),
            stays=[Stay(HERE.id, start, end) for page in days for start, end in page.stays],
            marks=[(HERE.id, at) for page in days for at in page.marks],
            goal=goal.title if goal else "",
            goal_since=goal.since if goal else 0,
            quieted=tell_quiet(held, now, self._calendar()) if held else None,
            pick_up=self._rows(now),
            hide_words=self._hidden,
            recent_goals=self._goals.recent(),
        )

    # -- telling -----------------------------------------------------------

    def changed(self) -> None:
        """Something of it is another now. Several changes at once are told together."""

        self._news.set()
        if not self._due:
            self._due = True
            asyncio.get_running_loop().call_soon(self._tell)

    def _tell(self) -> None:
        self._due, view = False, self._compose()
        if self._apart or self._last is None or not _same(self._last, view):
            self._last, self._apart = view, False
            self._say(view)

    # -- looking -----------------------------------------------------------

    async def run(self) -> NoReturn:
        """Look for as long as Cortex runs."""

        while True:
            pause = AWAY
            try:
                pause = self._look()
            except Exception:
                logger.exception("Nobody can say whether somebody is there")
            # The look has seen whatever came before it. What comes from here on it has not.
            self._news.clear()
            try:
                await self._day.keep()
            except Exception:
                logger.exception("The day could not be written down")
            await look_again(pause, self._news)

    def _look(self) -> float:
        if self.watched() != self._hidden:
            self.changed()
            self._onlookers()
        if day_of(self._clock.unix_ms(), self._calendar()) != self._as_of:
            # Nobody is to come back in the morning and find yesterday.
            self.changed()
        return self._day.look()


def _same(one: DayView, other: DayView) -> bool:
    """Whether they say the same. The marker of the present moment is always another one,
    and is news once it has moved by a minute."""

    if abs((one.table.now or 0) - (other.table.now or 0)) >= MINUTE_MS:
        return False
    table = one.table.model_copy(update={"now": other.table.now})
    return one.model_copy(update={"rev": other.rev, "table": table}) == other


__all__ = ["HERE", "Pages", "Today"]

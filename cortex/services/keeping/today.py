"""The document of the day: composed here, once for all surfaces.

Everybody who keeps something the day is made of says when it has changed. The document
is then composed anew and told to every surface, and once a minute while somebody works.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import NamedTuple, NoReturn, Protocol

from cortex.application.clock import Clock
from cortex.application.pace import look_again
from cortex.libs.ports.clients import Client
from cortex.libs.schemas.realtime import PageName
from cortex.libs.schemas.views import DaysView, DayView, PickUp, Quieted
from cortex.link.shared import DAY_MS
from cortex.services.keeping.day import AT_HAND, AWAY, Day, Page
from cortex.services.keeping.goals import Goals
from cortex.services.keeping.quiet import Quiet
from cortex.services.presentation.day import compose_day, compose_days
from cortex.services.presentation.facts import Begin, Facts, MacLane, Reading, Stay, Stretch
from cortex.services.presentation.hours import NIGHT_ENDS, at_hour, day_of
from cortex.services.presentation.line import (
    TheirDay,
    edges,
    their_day,
    tidy,
    total,
    without_breaks,
)
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.words import MINUTE_MS, Calendar

logger = logging.getLogger(__name__)

HERE = MacLane(id="here", label="This Mac", here=True)
A_PAGE = 14
"""So many past days are told at once."""
_A_WEEK = timedelta(days=7)
IN_SIGHT = 5.0
"""Seconds between two looks while somebody has something private in front of them: the day, a
request to Claude, or the list of those that went. The card, which is looked after as often, needs
none of its own then."""


@dataclass(frozen=True, slots=True)
class Elsewhere:
    """What the other Macs of this person have to do with the day."""

    here: MacLane = HERE
    lanes: Sequence[MacLane] = ()
    """The others."""
    stays: Sequence[Stay] = ()
    marks: Sequence[tuple[str, int]] = ()
    quieted: Quieted | None = None
    """Nothing is suggested here, because nobody knows what the others do."""


class Measured(NamedTuple):
    """What the estimate can tell of some time at this Mac."""

    readings: Sequence[Reading] = ()
    pieces: Sequence[Stretch] = ()
    hard: Sequence[Stretch] = ()
    asides: Sequence[Stretch] = ()
    estimated: bool = True
    """Otherwise nobody can say either that something was different."""


class Onward(Protocol):
    """Who knows what somebody can go on with, and where they could begin tomorrow."""

    def rows(self, now: int) -> tuple[tuple[PickUp, ...], str | None]:
        """And the Mac they are from, if that is another one and all can be opened at once."""

    def begin(self) -> Begin | None: ...


class Today:
    """Tells everybody how the day looks. ``say`` hands the document to every surface.

    ``measured`` tells what the estimate knows of the time between two moments, and ``before``
    when somebody was on this goal before they named it now. ``elsewhere`` tells from a moment on
    what happened at other Macs. ``watched`` says whether others can see this screen. Then the
    words are left out. That is asked for every document, and at every look, also while Cortex is
    paused: it is about the Mac, not about the person. ``onlookers`` is called when some have come
    or gone. ``beside`` says whether something else that is private stands on the screen.
    """

    def __init__(
        self,
        clock: Clock,
        calendar: Callable[[], Calendar],
        *,
        day: Day,
        goals: Goals,
        quiet: Quiet,
        measured: Callable[[int, int], Measured],
        before: Callable[[str, int], Stretch | None],
        onward: Onward,
        watched: Callable[[], bool],
        onlookers: Callable[[], None],
        say: Callable[[DayView], None],
        elsewhere: Callable[[int], Elsewhere] = lambda since: Elsewhere(),
        beside: Callable[[], bool] = lambda: False,
    ) -> None:
        self._clock = clock
        self._calendar = calendar
        self._day = day
        self._goals = goals
        self._quiet = quiet
        self._measured = measured
        self._before = before
        self._onward = onward
        self.watched = watched
        self._onlookers = onlookers
        self._beside = beside
        self._say = say
        self._elsewhere = elsewhere
        self._rev = 0
        self._last: DayView | None = None
        """What everybody knows who is there."""
        self._apart = False
        """Somebody has been told something else meanwhile."""
        self._hidden = False
        """The words were left out of the last document."""
        self._their_day = TheirDay(date.min, 0, 0)
        """As it was when somebody asked last."""
        self._due = False
        self._news = asyncio.Event()
        self._seen: set[tuple[Client, PageName]] = set()
        """Who has which of the private pages in front of them."""

    @property
    def began(self) -> int:
        """When the day began that they are at, in Unix milliseconds. It is not yet over at four in
        the morning for whoever is still up."""

        if not self._their_day.began <= self._clock.unix_ms() < self._their_day.until:
            self._their_day = self._which_day()
        return self._their_day.began

    def was_over(self, moment: int) -> bool:
        """The day that they were at then had ended already, by the clock."""

        calendar = self._calendar()
        return their_day(self.stays(), moment, calendar).date < day_of(moment, calendar)

    def held(self) -> Quieted | None:
        """The pause, the quiet or the end of the day that is in force here, in words."""

        held = self._quiet.told
        return None if held is None else tell_quiet(
            held, self._clock.unix_ms(), self._calendar(),
            written=self._quiet.written, by_hand=self._quiet.by_hand,
            is_a_break=self._quiet.is_a_break,
        )  # fmt: skip

    def _which_day(self) -> TheirDay:
        ended = self._ended
        return their_day(
            self.stays(), self._clock.unix_ms() if ended is None else ended, self._calendar()
        )

    @property
    def _ended(self) -> int | None:
        """When they ended the day, as long as that holds."""

        held = self._quiet.told
        return held.since if held is not None and held.kind == "day" else None

    @property
    def _stopped(self) -> int | None:
        """The same, or when they paused. Nothing is measured since."""

        held = self._quiet.told
        return held.since if held is not None and held.kind != "quiet" else None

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

        pages, others, calendar = await self._day.all(), self._elsewhere(0), self._calendar()
        stretches = without_breaks([*_stays(pages), *others.stays])
        there = {day_of(stretch[0].start, calendar) for stretch in stretches}
        page = sorted((d for d in there if before is None or d.isoformat() < before), reverse=True)
        facts = self._facts(pages, others, page[:A_PAGE])
        return await asyncio.to_thread(
            compose_days, facts, calendar, before=before, limit=A_PAGE
        )

    async def edges(self, day: date) -> tuple[int, int]:
        """Between which moments the page of this day lies."""

        pages, others = await self._day.all(), self._elsewhere(0)
        return edges(day, [*_stays(pages), *others.stays], self._calendar())

    async def days_with(self, at: int | None) -> DaysView:
        """The fourteen days that end with the one of this moment, or the latest if it is among
        them, or if none is given."""

        calendar = self._calendar()
        if at is None or day_of(self._clock.unix_ms(), calendar) - day_of(at, calendar) < _A_WEEK:
            return await self.past(None)
        return await self.past((day_of(at, calendar) + timedelta(days=1)).isoformat())

    def _compose(self) -> DayView:
        # A surface ignores what is older than what it has, also after a restart of Cortex.
        self._rev = max(self._rev + 1, self._clock.unix_ms())
        pages = self._day.pages()
        facts = self._facts(pages, self._elsewhere(self._since), list(pages))
        return compose_day(facts, self._calendar(), rev=self._rev)

    def _facts(
        self, pages: Mapping[date, Page], others: Elsewhere, drawn: Sequence[date]
    ) -> Facts:
        """``drawn`` are the days of which more is to be told than when somebody was there."""

        self._their_day = self._which_day()
        now, goal, calendar = self._clock.unix_ms(), self._goals.current, self._calendar()
        self._hidden = self.watched()
        measured = Measured()
        if drawn:
            last = max(drawn)
            ends = [end for _, end in pages[last].stays] if last in pages else []
            end = max([at_hour(last + timedelta(days=1), NIGHT_ENDS, calendar), *ends])
            measured = self._measured(at_hour(min(drawn), NIGHT_ENDS, calendar), end)
        rows, continue_from = self._onward.rows(now)
        return Facts(
            now=now,
            macs=(others.here, *others.lanes),
            stays=[*_stays(pages), *others.stays],
            marks=[*((HERE.id, at) for at in _marks(pages)), *others.marks],
            goal=goal.title if goal else "",
            goal_since=goal.since if goal else 0,
            goal_before=self._before(goal.title, goal.since) if goal else None,
            goal_written=self._goals.written,
            quieted=self.held() or others.quieted,
            pick_up=rows,
            continue_from=continue_from,
            stopped=self._stopped,
            begin=self._onward.begin() if self._ended is not None else None,
            hide_words=self._hidden,
            recent_goals=self._goals.recent(),
            readings=measured.readings,
            pieces=measured.pieces,
            hard=measured.hard,
            asides=measured.asides,
            estimated=measured.estimated,
        )

    # -- the line ----------------------------------------------------------

    def stays(self) -> list[Stay]:
        """The line of today and the week before it, on all Macs of this person."""

        return [*_stays(self._day.pages()), *self._elsewhere(self._since).stays]

    def worked(self) -> int:
        """Milliseconds of work today."""

        began = self.began
        return total(stay for stay in tidy(self.stays()) if stay.start >= began)

    def worked_since(self, moment: int) -> int:
        """The same since then, on all of their Macs."""

        lately = (stay for stay in tidy(self.stays()) if stay.end > moment)
        return total(replace(stay, start=max(stay.start, moment)) for stay in lately)

    def since_spoke(self) -> float | None:
        """Seconds since Cortex has said something last on any of their Macs, or ``None`` if nobody
        knows of anything. A mark that lies ahead is from before somebody set the clock back."""

        now, others = self._clock.unix_ms(), self._elsewhere(self._since).marks
        marks = [at for at in (*_marks(self._day.pages()), *(at for _, at in others)) if at <= now]
        return (now - max(marks)) / 1000 if marks else None

    def spoke_elsewhere(self) -> list[int]:
        """When Cortex has spoken at their other Macs, today and in the week before. What it said
        there, nobody tells."""

        return [at for _, at in self._elsewhere(self._since).marks]

    @property
    def _since(self) -> int:
        """From this moment on the days are at hand."""

        return self._clock.unix_ms() - AT_HAND * DAY_MS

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

    def watch(self, client: Client, page: PageName, *, on: bool) -> None:
        """Somebody sees this page, or does not any more. While they do, whatever is private on it is
        gone within ``IN_SIGHT`` once others see it too."""

        if on and client.open:
            self._seen.add((client, page))
            self.look_now()
        else:
            self._seen.discard((client, page))

    def gone(self, client: Client) -> None:
        self._seen = {(other, page) for other, page in self._seen if other is not client}

    def look_now(self) -> None:
        """Something else is on the screen now, and others may see it."""

        self._news.set()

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
        if not self._their_day.began <= self._clock.unix_ms() < self._their_day.until:
            # Nobody is to come back in the morning and find yesterday.
            self.changed()
        pause = self._day.look()
        return min(pause, IN_SIGHT) if self._seen or self._beside() else pause


def _stays(pages: Mapping[date, Page]) -> list[Stay]:
    return [Stay(HERE.id, start, end) for page in pages.values() for start, end in page.stays]


def _marks(pages: Mapping[date, Page]) -> list[int]:
    return [at for page in pages.values() for at in page.marks]


def _same(one: DayView, other: DayView) -> bool:
    """Whether they say the same. The marker of the present moment is always another one,
    and is news once it has moved by a minute."""

    if abs((one.table.now or 0) - (other.table.now or 0)) >= MINUTE_MS:
        return False
    table = one.table.model_copy(update={"now": other.table.now})
    return one.model_copy(update={"rev": other.rev, "table": table}) == other


__all__ = ["HERE", "IN_SIGHT", "Elsewhere", "Measured", "Today"]

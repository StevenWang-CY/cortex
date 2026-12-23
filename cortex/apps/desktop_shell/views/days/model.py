"""Which days are known, and what to ask for next. No Qt."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Final

from cortex.apps.desktop_shell.views.days.line import Row, row_of
from cortex.libs.schemas.views import DaysView, DayView, Finding, PastDay
from cortex.services.presentation.words import Calendar

LATEST: Final = ""
"""Asks for the latest days there are. Any other question is a date: those before it."""

_AFTER_ALL: Final = "~"
"""Behind a date it is later than that date, and earlier than the next one."""
_A_WEEK: Final = timedelta(days=7)
"""The document of the day also tells of the days since then, if there was work on them."""


class Days:
    """All days that were told so far, the latest first.

    A page of days is the truth about the time it covers: what is missing in it is gone.
    Pages come late, or twice, or not at all. While others may see the screen, nothing is in
    here that is not for them.
    """

    def __init__(self) -> None:
        self.rows: tuple[Row, ...] = ()
        self.before: str | None = None
        """Ask with this date for more. Without one, these are all there are."""
        self.again: str | None = None
        """Ask with this date for days that are in the list already. A new reading begins with
        the latest days and goes through all: some may have been erased, or come after all."""
        self.finding: Finding | None = None
        self.quiet: tuple[int, int] | None = None
        """The hours in which Cortex says nothing because of a finding, told or not."""
        self.known = False
        """Somebody has answered, if only that there is nothing yet."""
        self.in_vain = False
        """Something is missing, and nobody has answered."""
        self.watched = False
        """Others may see the screen."""
        self._put_away = ""
        """The finding that somebody has read, until Cortex tells it no more."""
        self._asked: list[str] = []

    def day(self, date: str) -> PastDay | None:
        return next((row.day for row in self.rows if row.day.date == date), None)

    # -- asking ------------------------------------------------------------

    def ask(self, before: str, *, anew: bool = False) -> bool:
        """Note a question. Says no if somebody is waiting for its answer already, unless that
        one may be from before something that has just happened: then it is asked ``anew``."""

        if before in self._asked and not anew:
            return False
        self._asked.append(before)
        return True

    def lose(self) -> None:
        """Nobody has answered for a long time. Everything may be asked again."""

        self.in_vain = self.missing
        self._asked.clear()

    def let_go(self) -> None:
        """Nobody waits for an answer any more."""

        self.in_vain = False
        self._asked.clear()

    @property
    def waiting(self) -> bool:
        return bool(self._asked)

    @property
    def missing(self) -> bool:
        """Something that was asked for is not there yet at all, and not only a little old."""

        return not self.known or self.before in self._asked

    # -- hearing -----------------------------------------------------------

    def take(self, page: DaysView, calendar: Calendar) -> None:
        """Put a page in its place."""

        until = self._question_of(page)
        if until is None:
            if not page.days:
                return
            # Nobody waits for it. If it is not the latest, it knows of nothing later than itself.
            newest = page.days[0].date
            latest = not self.rows or newest >= self.rows[0].day.date
            until = LATEST if latest else newest + _AFTER_ALL
        since = page.before or ""
        told = {row.day.date: row for row in self.rows}
        later = [row for row in self.rows if until != LATEST and row.day.date >= until]
        earlier = [row for row in self.rows if row.day.date < since]
        fresh = [row_of(day, told.get(day.date), calendar, bare=self.watched) for day in page.days]
        self.rows = (*later, *fresh, *earlier)
        self.known, self.in_vain = True, False
        if until == LATEST and not self.watched:
            self.quiet = page.quiet
            if page.finding is None or page.finding.id != self._put_away:
                self.finding, self._put_away = page.finding, ""
        if not earlier:
            self.before = page.before
        if until in (LATEST, self.again):
            self.again = page.before if earlier else None

    def put_away(self) -> None:
        """Somebody has read the finding. A document that is on its way may still tell it."""

        if self.finding is not None:
            self._put_away = self.finding.id
            self.finding = None

    def watch(self, watched: bool, calendar: Calendar) -> bool:
        """Whether others may see the screen. Says whether that is news.

        What is not for them goes at once. It is not kept for later: once nobody looks on any
        more, the list is out of date until all of it has been told again.
        """

        if watched == self.watched:
            return False
        self.watched = watched
        if watched:
            self.finding = self.quiet = None
            self.rows = tuple(row_of(row.day, row, calendar, bare=True) for row in self.rows)
        return True

    def go_on(self, now: DayView, calendar: Calendar) -> bool:
        """Today as it is now. The document of the day also has a line for each of the days before.

        Says no if the list is out of date: one of them is missing in it, was erased since, or
        another Mac has told more about it; or something was told for others to see.
        """

        latest = [day for day in reversed(now.week) if day.date <= now.day]
        if latest and self.rows and latest[0].date == now.day == self.rows[0].day.date:
            # Only on its own large line somebody can press on a part of it.
            table = latest[0].table.model_copy(update={"parts": now.table.parts})
            today = latest[0].model_copy(update={"table": table})
            self.rows = (row_of(today, self.rows[0], calendar, bare=self.watched), *self.rows[1:])
        if not self.watched and any(row.bare for row in self.rows):
            return False
        since = latest[-1].date if latest else (date.fromisoformat(now.day) - _A_WEEK).isoformat()
        known = [_outline(row.day) for row in self.rows if row.day.date >= since]
        return known == [_outline(day) for day in latest]

    def turn_to(self, today: str, calendar: Calendar) -> None:
        """Nobody has told anything since yesterday, maybe. It is not called today any more."""

        for row in self.rows[:1]:
            if row.is_today and row.day.date != today:
                name = calendar.weekday(date.fromisoformat(row.day.date))
                table = row.day.table.model_copy(update={"now": None})
                day = row.day.model_copy(update={"label": name, "table": table})
                self.rows = (row_of(day, None, calendar, bare=row.bare), *self.rows[1:])

    def _question_of(self, page: DaysView) -> str | None:
        """What this answers: the nearest date after it that was asked for. The latest days have
        none after them."""

        first = page.days[0].date if page.days else ""
        question = min((before for before in self._asked if first < before), default=LATEST)
        if question not in self._asked:
            return None
        self._asked.remove(question)
        return question


def _outline(day: PastDay) -> tuple[object, ...]:
    """What is true of a day however it is told. How deep the work was is settled only later."""

    table = day.table
    strokes = tuple((stroke.lane, stroke.start, stroke.end) for stroke in table.strokes)
    return day.date, tuple(lane.label for lane in table.lanes), strokes


__all__ = ["LATEST", "Days"]

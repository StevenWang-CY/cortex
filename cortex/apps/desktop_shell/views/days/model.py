"""Which days are known, and what to ask for next. No Qt."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Final

from cortex.apps.desktop_shell.views.days.line import Row, row_of
from cortex.libs.schemas.views import DaysView, DayView, PastDay
from cortex.services.presentation.day import RECENT
from cortex.services.presentation.words import Calendar

LATEST: Final = ""
"""Asks for the latest days there are. Any other question is a date: those before it."""

_AFTER_ALL: Final = "~"
"""Behind a date it is later than that date, and earlier than the next one."""
_A_WEEK: Final = timedelta(days=7)
"""The document of the day also tells of the days since then, if there was work on them, and of
the last ``RECENT`` at most."""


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
        self.known = False
        """Somebody has answered, if only that there is nothing yet."""
        self.in_vain = False
        """Something is missing, and nobody has answered."""
        self.watched = False
        """Others may see the screen."""
        self._asked: list[str] = []
        self._meanwhile: DayView | None = None
        """The document of the day, if it came while somebody waits for the latest days. Their
        answer may be from before it."""

    def day(self, date: str) -> PastDay | None:
        return next((row.day for row in self.rows if row.day.date == date), None)

    # -- asking ------------------------------------------------------------

    def ask(self, before: str) -> bool:
        """Note a question. Says no if somebody is waiting for its answer already."""

        if before in self._asked:
            return False
        self._asked.append(before)
        return True

    def lose(self) -> None:
        """Nobody has answered for a long time. Everything may be asked again."""

        self.in_vain = self.missing
        self._no_longer_wait()

    def let_go(self) -> None:
        """Nobody waits for an answer any more."""

        self.in_vain = False
        self._no_longer_wait()

    def _no_longer_wait(self) -> None:
        self._asked.clear()
        self._meanwhile = None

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
        if not earlier:
            self.before = page.before
        if until in (LATEST, self.again):
            self.again = page.before if earlier else None
        if until == LATEST and self._meanwhile is not None:
            now, self._meanwhile = self._meanwhile, None
            if not self.go_on(now, calendar):
                self.again = LATEST

    def watch(self, watched: bool, calendar: Calendar) -> bool:
        """Whether others may see the screen. Says whether that is news.

        What is not for them goes at once. It is not kept for later: once nobody looks on any
        more, the list is out of date until all of it has been told again.
        """

        if watched == self.watched:
            return False
        self.watched = watched
        if watched:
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
        if LATEST in self._asked:
            self._meanwhile = now
        if not self.watched and any(row.bare for row in self.rows):
            return False
        since = (date.fromisoformat(now.day) - _A_WEEK).isoformat()
        if latest and len(now.week) == RECENT:
            since = latest[-1].date
        known = [_outline(row.day) for row in self.rows if row.day.date >= since]
        return known == [_outline(day) for day in latest]

    def erase(self, date: str) -> None:
        """This one is gone. Whoever has it in a document that comes after this knows better."""

        self.rows = tuple(row for row in self.rows if row.day.date != date)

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

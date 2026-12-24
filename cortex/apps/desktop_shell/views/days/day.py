"""One day, large, and under it what it was made of."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, GUTTER, SECTION, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Beside, Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.days.chapters import Chapters
from cortex.apps.desktop_shell.views.days.erase import EraseDay
from cortex.apps.desktop_shell.views.days.missing import Missing
from cortex.apps.desktop_shell.views.days.saying import about_a_day
from cortex.apps.desktop_shell.views.days.story import tell
from cortex.apps.desktop_shell.views.now import Away
from cortex.apps.desktop_shell.views.said import HowItWas
from cortex.apps.desktop_shell.views.waiting import Stage
from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.views import PastDay
from cortex.libs.schemas.views import Timetable as Table
from cortex.services.presentation.day import emptied
from cortex.services.presentation.words import Calendar

_NONE_YET: Final = Table(start=0, end=1, spoken="")


class DayPage(Page):
    """The row that somebody opened in the list: its name, its line and its total, at full size."""

    left = Signal()
    """Back to all days."""

    def __init__(self) -> None:
        super().__init__(side=GUTTER, top=SNUG, bottom=SECTION)
        self.back = Button("All days")
        self.back.clicked.connect(self.left)
        self.name = Text("", "lead")
        self.date = Text("", "body", "ink_2")
        self.total = Text("", "lead", "ink_2")
        self.table = DayLine(_NONE_YET, "page", margin=GUTTER)
        self.how_it_was = HowItWas(self.table)
        self.chapters = Chapters()
        self.why = Missing(then=self)
        """Why there are no chapters."""
        self.erase = EraseDay(then=self.back)
        self.open("")

        above = Bar()
        above.put(self.back)
        words, head = Column(), QWidget()
        words.put(self.name)
        words.put(self.date, 2)
        Beside(head, words, self.total, line=self.name.baseline)
        self.column.put(above)
        self.column.put(head, SNUG)
        self.column.put(self.table, BLOCK, side=0)
        self.column.put(self.how_it_was, side=0)
        self.column.put(self.chapters, SNUG)
        self.column.put(self.why, BLOCK)
        self.column.put(self.erase, BLOCK)

    # -- what is known ------------------------------------------------------

    def open(self, day: str) -> None:
        """A day by its date, or none. Nobody has said anything about it yet."""

        self.how_it_was.close_it()
        self.erase.begin_anew()
        self.opened = day
        self.was_erased = False
        """From here. It stays open, and is one on which nothing was kept."""
        self._shown: PastDay | None = None
        self._reports: tuple[SessionReport, ...] | None = None
        self._unreadable = 0
        self._elsewhere: tuple[GoalElsewhere, ...] = ()
        self._erasing = ""
        self._failed = False

    def hear(
        self, reports: tuple[SessionReport, ...] | None, unreadable: int,
        elsewhere: tuple[GoalElsewhere, ...] = (), erasing: str = "",
    ) -> None:
        """What this Mac has kept of it, or ``None`` if nobody could read that, what the others have
        told, and what goes if somebody erases it. What was told a minute ago is better than nothing."""

        self._failed = reports is None
        if reports is not None:
            self._reports, self._unreadable, self._elsewhere = reports, unreadable, elsewhere
            self._erasing = erasing

    def empty(self) -> None:
        """The day that is open was erased."""

        shown = self._shown
        self.open(self.opened)
        if shown is not None:
            self._shown, self._reports, self.was_erased = emptied(shown), (), True

    @property
    def last_seen(self) -> PastDay | None:
        """The day that is open, if it is in no list any more because somebody erases it here. Cortex
        tells the others of it before it answers whoever has pressed."""

        return self._shown if self.was_erased or self.erase.waits else None

    # -- drawing ------------------------------------------------------------

    def show_day(
        self, day: PastDay, line: Table, calendar: Calendar, *,
        held: bool, watched: bool, away: Away | None, waits: Stage,
    ) -> None:
        """``line`` is that of the day at this moment. ``held``: Cortex is paused. ``watched``:
        others may see the screen. ``waits``: how it stands with the question for the reports."""

        self._shown = day
        # The day of somebody who has not begun yet has nothing in it to erase.
        self.erase.offer(self._erasing if away is None and day.table.strokes else "")
        self.name.setText(day.label)
        self.date.setText(day.detail)
        self.total.setText(day.total)
        self.table.set_table(line, held=held)
        reports = self._reports
        self.chapters.tell(() if reports is None else tell(
            day, reports, calendar, unreadable=self._unreadable, elsewhere=self._elsewhere,
        ))
        self.why.say(about_a_day(
            away, watched=watched, told=reports is not None, failed=self._failed,
            long=waits == "long", in_vain=waits == "lost",
        ))


__all__ = ["DayPage"]

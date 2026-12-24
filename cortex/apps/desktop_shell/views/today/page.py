"""The first place in the window: what somebody is on, and how the day went."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from typing import Final

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, GUTTER, SECTION, SNUG, TIGHT
from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.timetable import Timetable
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.now import Running, marked, this_moment
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.today.below import Evening, PickUps
from cortex.apps.desktop_shell.views.today.foot import Foot
from cortex.apps.desktop_shell.views.today.goal import ABOVE, Goal
from cortex.apps.desktop_shell.views.today.model import STOPS_WITHIN_MS, Latest, Sight
from cortex.libs.schemas.views import DayView
from cortex.libs.schemas.views import Timetable as Table
from cortex.services.presentation.words import MINUTE_MS, Calendar

_BLANK: Final = "\u00a0"
"""A line that is there and says nothing."""
_NO_DAY: Final = Table(start=0, end=1, spoken="")
_LATE_MS: Final = 2_000
"""Qt may ring a twentieth too early, and then it would be too early to say anything."""


class TodayPage(QWidget):
    """Draws the documents, and says what was pressed.

    Its owner calls ``apply_day`` for every document, and ``apply_running`` when Cortex comes
    or goes. After a press the page waits for the document that answers it.
    """

    SIZE: Final = (400, 700)
    """What the window should offer, and the least that all of it can live with."""
    LEAST: Final = (400, 480)

    goal_set = Signal(str)
    """Empty: the person works on nothing in particular."""
    paused = Signal(object)
    """A ``PauseAct``."""
    picked = Signal(object)
    """Rows to carry on with here: a tuple of their ids."""
    picked_for_tomorrow = Signal(str)
    """The row to begin with tomorrow: a ``PickUpAct`` with ``tomorrow``."""
    start_wanted = Signal()
    quit_wanted = Signal()
    still = Signal(bool)
    """Nothing is measured, or it is again: the mark at the head of the window shows it."""

    def __init__(
        self, kept: MutableMapping[str, str], *, calendar: Callable[[], Calendar],
        now: Callable[[], int] = this_moment,
    ) -> None:
        """``kept`` outlives the app: on which day the line has drawn itself. ``now`` tells the
        time in Unix milliseconds."""

        super().__init__()
        self._now, self._calendar = now, calendar
        self._latest = Latest()
        self._still = True
        self._first_look = FirstLook(kept)

        self.sentence = LiveText("", "lead", aloud=True)
        self.goal = Goal()
        self.detail = Text("", "body", "ink_2")
        self.timetable = Timetable(_NO_DAY, "window", margin=GUTTER)
        self.evening = Evening()
        self.pick_ups = PickUps()
        self.foot = Foot()

        self.page = Page(side=GUTTER, bottom=SNUG)
        self.page.column.put(self.sentence, SECTION)
        self.page.column.put(self.goal, SECTION - ABOVE)
        self.page.column.put(self.detail, TIGHT)
        self.page.column.put(self.timetable, GUTTER, side=0)
        self.page.column.put(self.evening, BLOCK)
        self.page.column.put(self.pick_ups, BLOCK)
        whole = Column(self)
        whole.put(self.page, takes_the_rest=True)
        whole.put(Edge(self.page))
        whole.put(self.foot)

        self.goal.meant.connect(self._set_goal)
        self.goal.changed.connect(self._draw)
        for pressed in (self.evening.chosen, self.pick_ups.picked, self.foot.pressed):
            # Before anything else comes of it.
            pressed.connect(self.goal.finish)
        self.evening.chosen.connect(self.picked_for_tomorrow)
        self.pick_ups.picked.connect(self.picked)
        self.foot.paused.connect(self.paused)
        self.foot.start_wanted.connect(self.start_wanted)
        self.foot.quit_wanted.connect(self.quit_wanted)

        self._minute = QTimer(self, interval=MINUTE_MS)
        self._too_long = QTimer(self, singleShot=True, interval=STOPS_WITHIN_MS + _LATE_MS)
        for timer in (self._minute, self._too_long):
            timer.timeout.connect(self._draw)
        self._seen = Seen(self)
        self._seen.changed.connect(self._come_or_go)

    @property
    def is_still(self) -> bool:
        return self._still

    # -- what the owner says ------------------------------------------------

    def apply_day(self, day: DayView) -> None:
        self._latest.hear_day(day)
        self._draw()

    def apply_running(self, running: Running, title: str = "", text: str = "") -> None:
        """``title`` and ``text`` are for the person, if it could not be started or stopped:
        what happened, and what to do about it."""

        self._latest.hear_running(running, self._now(), title, text)
        if running == "stopping":
            self._too_long.start()
        self._draw()

    def pause_or_resume(self) -> None:
        """For a key that does so from anywhere in the window."""

        self.foot.pause_or_resume()

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        sight = self._latest.sight(self._now(), self._calendar())
        if sight.still != self._still:
            self._still = sight.still
            self.still.emit(sight.still)
        self.foot.tell(sight.main, sight.last)
        if sight.goal is not None:
            self.goal.tell(sight.goal, sight.recent_goals)
        if not sight.hears_goals:
            self.goal.end()
        self._draw_first_lines(sight)
        self._draw_day(sight)
        self.evening.tell(sight.told, sight.begin)
        self.pick_ups.tell(sight.rows, sight.continue_from)
        at = self.window().focusWidget()
        if at is not None and self.isAncestorOf(at) and not at.isVisibleTo(self):
            # In a window behind others Qt leaves the keyboard on what is gone.
            self.window().setFocus()

    def _draw_first_lines(self, sight: Sight) -> None:
        asked = sight.goal is not None or self.goal.field is not None
        present(self.goal, asked)
        self.sentence.tell("" if asked else sight.title)
        said = sight.detail
        if asked and not sight.goal:
            # The question, or the line, stands where these words would be.
            said = f"{sight.title} {sight.detail}".rstrip()
        # What was said about the last goal does not hold for the new one.
        self.detail.setText(said if self.goal.settled or sight.goal is None else _BLANK)

    def _draw_day(self, sight: Sight) -> None:
        table = sight.table
        present(self.timetable, table is not None)
        if table is not None:
            if self.goal.is_marked and not sight.still:
                # There is one highlighter, and at this moment it is over the old goal.
                table = marked(table, None)
            self.timetable.set_table(table, held=sight.still)
            if table.strokes:
                self.timetable.draw_itself(self._first_look, sight.day)

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        self._draw()
        super().showEvent(event)

    def _come_or_go(self, seen: bool) -> None:
        """No clock runs for a window that nobody can see."""

        if seen:
            self._minute.start()
            self._draw()
        else:
            self._minute.stop()

    # -- pressing -----------------------------------------------------------

    def _set_goal(self, goal: str) -> None:
        self._draw()
        self.goal_set.emit(goal)


__all__ = ["TodayPage"]

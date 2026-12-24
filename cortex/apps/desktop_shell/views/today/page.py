"""The first place in the window: what somebody is on, and how the day went."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from typing import Final

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QResizeEvent, QShortcut, QShowEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, GUTTER, SECTION, SNUG, TIGHT
from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.day_line import DayLine
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.apps.desktop_shell.views.now import Away, marked, this_moment
from cortex.apps.desktop_shell.views.said import HowItWas
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.today.below import Evening, PickUps
from cortex.apps.desktop_shell.views.today.foot import Foot
from cortex.apps.desktop_shell.views.today.goal import ABOVE, Goal
from cortex.apps.desktop_shell.views.today.model import Heard, Sight
from cortex.libs.schemas.views import DayView
from cortex.libs.schemas.views import Timetable as Table
from cortex.services.presentation.words import MINUTE_MS, Calendar

_BLANK: Final = "\u00a0"
"""A line that is there and says nothing."""
_NO_DAY: Final = Table(start=0, end=1, spoken="")
_EDGE: Final = 1
"""The line under a page that is cut keeps its place."""


class TodayPage(QWidget):
    """Draws the documents, and says what was pressed.

    Its owner calls ``apply_day`` for every document, and ``apply_away`` when Cortex comes or
    goes. After a press the page waits for the document that answers it.
    """

    WIDE: Final = 400, 640 + 2 * GUTTER
    """The least and the most. In a longer row nobody finds the end that belongs to a beginning."""

    settled = Signal()
    """All of it may have another height now: see :meth:`height_at`."""
    goal_set = Signal(str)
    """Empty: the person works on nothing in particular."""
    paused = Signal(object)
    """A ``PauseAct``."""
    picked = Signal(object)
    """Rows to carry on with here: a tuple of their ids."""
    picked_for_tomorrow = Signal(str)
    """The row to begin with tomorrow: a ``PickUpAct`` with ``tomorrow``."""
    said = Signal(object)
    """How a stretch of the day was: a ``SaidAct``."""
    remedy_wanted = Signal(str)
    """While Cortex is not there, or to quit: a ``Remedy``."""
    company_wanted = Signal()
    """Somebody wants to connect a browser or an editor."""
    still = Signal(bool)
    """Nothing is measured, or it is again: the mark at the head of the window shows it."""

    def __init__(
        self, kept: MutableMapping[str, str], *, calendar: Callable[[], Calendar],
        clock: Callable[[], int] = this_moment,
    ) -> None:
        """``kept`` outlives the app: on which day the line has drawn itself. ``clock`` tells the
        time in Unix milliseconds."""

        super().__init__()
        self._clock, self._calendar = clock, calendar
        self._heard = Heard()
        self._still = True
        self._first_look = FirstLook(kept)

        self.sentence = LiveText("", "lead", aloud=True)
        self.goal = Goal()
        self.detail = Text("", "body", "ink_2")
        self.timetable = DayLine(_NO_DAY, "window", margin=GUTTER)
        self.how_it_was = HowItWas(self.timetable)
        self.evening = Evening()
        self.pick_ups = PickUps()
        self.foot = Foot()

        self.page = Page(side=GUTTER, bottom=SNUG)
        self.page.column.put(self.sentence, SECTION)
        self.page.column.put(self.goal, SECTION - ABOVE)
        self.page.column.put(self.detail, TIGHT)
        self.page.column.put(self.timetable, GUTTER, side=0)
        self.page.column.put(self.how_it_was, side=0)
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
            pressed.connect(self.how_it_was.close_it)
        self.timetable.pressed.connect(self.goal.finish)
        self.goal.headline.clicked.connect(self.how_it_was.close_it)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self.how_it_was, self.how_it_was.close_it)
        self.how_it_was.said.connect(self.said)
        self.evening.chosen.connect(self.picked_for_tomorrow)
        self.pick_ups.picked.connect(self.picked)
        self.foot.goal_wanted.connect(self._write_a_goal)
        self.foot.paused.connect(self.paused)
        self.foot.remedy_wanted.connect(self.remedy_wanted)
        self.foot.company_wanted.connect(self.company_wanted)

        self._minute = QTimer(self, interval=MINUTE_MS)
        self._minute.timeout.connect(self._draw)
        self._seen = Seen(self)
        self._seen.changed.connect(self._come_or_go)
        self.page.settled.connect(self.settled)

    @property
    def is_still(self) -> bool:
        return self._still

    def height_at(self, width: int) -> int:
        """How high all of it is in a window of this width."""

        return sum(part.heightForWidth(width) for part in (self.page.content, self.foot)) + _EDGE

    # -- what the owner says ------------------------------------------------

    def apply_day(self, day: DayView) -> None:
        self._heard.hear_day(day)
        self._draw()

    def apply_away(self, away: Away | None) -> None:
        """Why Cortex is not there, or ``None`` if it is."""

        self._heard.hear_away(away)
        self._draw()

    def apply_alone(self, alone: bool) -> None:
        """Whether Cortex still has nobody who could tell it which page or file is in front of
        somebody. Then it has nothing to suggest, and whoever does not know why waits in vain."""

        if alone is not self._heard.alone:
            self._heard.alone = alone
            self._draw()

    def pause_or_resume(self) -> None:
        """For a key that does so from anywhere in the window."""

        self.foot.pause_or_resume()

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        sight = self._heard.sight(self._clock(), self._calendar())
        if sight.still != self._still:
            self._still = sight.still
            self.still.emit(sight.still)
        self.foot.tell(sight, writes=self.goal.field is not None or not self.goal.settled)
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
        self.settled.emit()

    def _draw_first_lines(self, sight: Sight) -> None:
        writes, waits = self.goal.field is not None, sight.goal is not None and not self.goal.settled
        about_a_goal = writes or waits or sight.asks or bool(sight.goal)
        present(self.goal, about_a_goal)
        self.sentence.tell("" if about_a_goal else sight.title)
        said = sight.detail
        if writes and not (sight.asks or sight.goal):
            # The line stands where these words would be.
            said = f"{sight.title} {sight.detail}"
        # What was said about the last goal does not hold for the new one.
        self.detail.setText(_BLANK if waits else said)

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

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        """In a wider window the same words need fewer lines."""

        super().resizeEvent(event)
        self.settled.emit()

    @called_by_qt
    def event(self, event: QEvent) -> bool:
        done = super().event(event)
        if event.type() is QEvent.Type.LayoutRequest:
            self.settled.emit()
        return done

    def _come_or_go(self, seen: bool) -> None:
        """No clock runs for a window that nobody can see."""

        if seen:
            self._minute.start()
            self._draw()
        else:
            self._minute.stop()

    # -- pressing -----------------------------------------------------------

    def _write_a_goal(self) -> None:
        """At the top, where the day was told until now."""

        self.sentence.tell("")
        present(self.goal, True)
        self.goal.begin(self.foot.goal)

    def _set_goal(self, goal: str) -> None:
        self._draw()
        self.goal_set.emit(goal)


__all__ = ["TodayPage"]

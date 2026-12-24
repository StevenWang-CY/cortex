"""The place "Days": all of them, or the one that somebody opened."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QShowEvent
from PySide6.QtWidgets import QStackedLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.days.day import DayPage
from cortex.apps.desktop_shell.views.days.foot import Where, ask_where
from cortex.apps.desktop_shell.views.days.line import quiet_hours, ruler
from cortex.apps.desktop_shell.views.days.list_page import ListPage
from cortex.apps.desktop_shell.views.days.model import LATEST, Days
from cortex.apps.desktop_shell.views.days.saying import about_days, away_while
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.now import Running, marked, this_moment
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.views import DaysView, DayView, FindingAct
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import MINUTE_MS, Calendar


class DaysPage(QWidget):
    """Draws the days it is told, and asks for those it does not have.

    ``days_wanted`` has a date and asks for the days before it, or it is empty and asks for the
    latest. ``report_wanted`` has the date of the day that is open. Answers may come late,
    twice or never: each says itself what it is about. Nobody is asked while nobody can see the
    page, while Cortex is not there, or for what others would see.
    """

    SIZE: Final = (860, 640)
    """What the window should offer, and the least that all of it can live with."""
    LEAST: Final = (480, 420)

    days_wanted = Signal(str)
    report_wanted = Signal(str)
    export_wanted = Signal(str, str)
    """Where to, and "csv" or "json"."""
    finding_pressed = Signal(object)
    """A ``FindingAct``. Right after it the latest days are asked for, for they say what came of it."""
    start_wanted = Signal()

    def __init__(
        self, *, calendar: Callable[[], Calendar], now: Callable[[], int] = this_moment,
        where: Where = ask_where,
    ) -> None:
        """``now`` tells the time in Unix milliseconds."""

        super().__init__()
        self._calendar, self._now = calendar, now
        self._days = Days()
        self._away = away_while("starting")
        """Until somebody says that Cortex is there."""
        self._held = False
        self._rev = -1

        self.list, self.day = ListPage(where), DayPage()
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self.list)
        self._stack.addWidget(self.day)
        for key in (QKeySequence(Qt.Key.Key_Escape), QKeySequence(QKeySequence.StandardKey.Back)):
            # Wherever the keyboard is in the window. It is deaf while no day is open.
            QShortcut(key, self.day, self.close_day)

        self.list.days.opened.connect(self.open_day)
        self.list.near_the_end.connect(self._ask_for_more)
        self.list.why.acted.connect(self._act)
        self.list.finding.pressed.connect(self._press_finding)
        self.list.foot.wanted.connect(self.export_wanted)
        self.day.left.connect(self.close_day)
        self.day.why.acted.connect(self._act)

        self._for_days, self._for_report = Waiting(self), Waiting(self)
        self._for_days.lost.connect(self._days.lose)
        for waiting in (self._for_days, self._for_report):
            waiting.slow.connect(self._draw)
            waiting.lost.connect(self._draw)
        self._minute = QTimer(self, interval=MINUTE_MS)
        self._minute.timeout.connect(self._draw)
        self._seen = Seen(self)
        self._seen.changed.connect(self._come_or_go)

    # -- what it is told ----------------------------------------------------

    def apply_days(self, view: DaysView) -> None:
        self._days.take(view, self._calendar())
        if not self._days.waiting:
            self._for_days.end()
        if self._days.again is not None:
            self._ask(self._days.again)
        self._draw()

    def apply_day(self, view: DayView) -> None:
        """Today goes on. The document of the day also says whether Cortex is paused, and
        whether others may see this screen."""

        if view.rev < self._rev:
            return
        self._rev = view.rev
        self._held = view.quieted is not None and view.quieted.kind != "quiet"
        calendar = self._calendar()
        others_came_or_left = self._days.watch(view.hide_words, calendar)
        if others_came_or_left:
            # What is known, and what is under way, was told for other eyes.
            self._stop_waiting()
            self.day.open(self.day.opened)
        self._days.turn_to(view.day, calendar)
        if not self._days.go_on(view, calendar) or others_came_or_left:
            self._ask(LATEST)
        if others_came_or_left or self.day.opened == view.day:
            self._ask_for_report()
        self._draw()

    def apply_day_report(
        self, date: str, reports: tuple[SessionReport, ...] | None, error: str = "",
        unreadable: int = 0, elsewhere: tuple[GoalElsewhere, ...] = (),
    ) -> None:
        """What this Mac has kept of one day, how much of that it could not read, and what the
        other Macs have told of it. With ``None`` or an ``error`` nobody could read any of it."""

        if date == self.day.opened and not self._days.watched:
            self._for_report.end()
            self.day.hear(None if error else reports, unreadable, elsewhere)
            self._draw()

    def apply_export(self, path: str, trouble: str = "", incomplete: bool = False) -> None:
        """The file is there, or it is not. ``trouble`` is a sentence for the person."""

        self.list.foot.hear(path, trouble, incomplete)

    def apply_running(self, running: Running, title: str = "", text: str = "") -> None:
        """When Cortex is back, everything is asked anew. ``title`` and ``text`` say why it could
        not be started or stopped, if so."""

        away = away_while(running, title, text)
        if away == self._away:
            return
        # A Cortex that has been away counts its documents anew.
        self._away, self._rev = away, -1
        self._stop_waiting()
        self._ask_for_all()

    # -- asking -------------------------------------------------------------

    def _come_or_go(self, seen: bool) -> None:
        """Whoever comes here wants to see how it is now. For a page that nobody can see nothing
        is asked, and no clock runs."""

        if seen:
            self._minute.start()
        else:
            self._minute.stop()
            self._stop_waiting()
        self._ask_for_all()

    def _ask_for_all(self) -> None:
        self._ask(LATEST)
        self._ask_for_report()
        self._draw()

    def _ask(self, before: str, *, anew: bool = False) -> None:
        if self._can_ask and self._days.ask(before, anew=anew):
            self._for_days.begin()
            self.days_wanted.emit(before)

    def _ask_for_more(self) -> None:
        """Somebody comes near the end. If nobody has answered there, it is for them to try again."""

        if self._days.before is not None and not self._days.in_vain:
            self._ask(self._days.before)

    def _ask_for_report(self) -> None:
        if self._can_ask and self.day.opened and not self._days.watched:
            self._for_report.begin()
            self.report_wanted.emit(self.day.opened)

    @property
    def _can_ask(self) -> bool:
        return self._away is None and self._seen.now

    def _stop_waiting(self) -> None:
        self._for_days.end()
        self._for_report.end()
        self._days.let_go()

    def _act(self) -> None:
        """The button beside the reason why something is missing."""

        if self._away is not None:
            self.start_wanted.emit()
        elif self.day.opened:
            self._ask_for_report()
            self._for_report.notice()
        else:
            self._ask(self._days.before or LATEST)
            self._for_days.notice()

    def _press_finding(self, act: FindingAct) -> None:
        if act.act == "close":
            self._days.put_away()
        self.finding_pressed.emit(act)
        # An answer that is under way may be from before.
        self._ask(LATEST, anew=True)
        self._draw()

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        """All of it, as it is at this moment. What is the same is not touched."""

        days, calendar, today = self._days, self._calendar(), self._today()
        days.turn_to(today, calendar)
        hours, quiet = ruler(days.rows, calendar), quiet_hours(days.quiet, calendar)
        self.list.show_days(days.rows, hours, quiet)
        self.list.finding.tell(days.finding, there=self._away is None)
        self.list.offer(f"Cortex days {today}" if self._away is None else "")
        self.list.why.say(about_days(
            self._away, any_days=bool(days.rows), more=days.before is not None, missing=days.missing,
            long=self._for_days.stage == "long", in_vain=days.in_vain,
        ))
        opened = days.day(self.day.opened)
        if opened is not None:
            line = marked(opened.table, self._now() if self._away is None else None)
            self.day.show_day(
                opened, line, calendar, held=self._held, watched=days.watched, away=self._away,
                waits=self._for_report.stage,
            )
        else:
            # It was erased, or none is open.
            self.close_day()
        self.list.look_ahead()

    def _today(self) -> str:
        return day_of(self._now(), self._calendar()).isoformat()

    @called_by_qt
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        """The first look is right already, whoever is asked and whenever they answer."""

        super().showEvent(event)
        self._draw()

    # -- the list and one day of it -----------------------------------------

    def open_day(self, date: str) -> None:
        """One of the days in the list. Any other opens nothing."""

        day = self._days.day(date)
        if day is None:
            return
        self._for_report.end()
        self.day.open(date)
        self.list.days.go_to(date)
        self._draw()
        self.day.verticalScrollBar().setValue(0)
        # Whoever came by mouse has the page itself, so that the arrows and Space scroll it.
        self._turn_to(self.day, self.day.back, or_else=self.day)
        say(self.day.name, f"{day.label}, {day.detail}")
        self._ask_for_report()

    def close_day(self) -> None:
        if not self.day.opened:
            return
        self._for_report.end()
        self.day.open("")
        self._turn_to(self.list, self.list.days, or_else=self.list.days)

    def _turn_to(self, page: QWidget, part: QWidget, *, or_else: QWidget) -> None:
        """Show the other page. A keyboard that is on this one goes along to ``part``, or
        without a ring to something ``else``."""

        at = self.window().focusWidget()
        here, by_key = at is not None and self.isAncestorOf(at), is_by_key(at)
        if at is not None and here:
            # Left alone, Qt gives it to a part of its own choice and tells nobody why.
            at.clearFocus()
        self._stack.setCurrentWidget(page)
        if here:
            give_keyboard(part if by_key else or_else, by_key=by_key)
            deafen(part)


__all__ = ["DaysPage"]

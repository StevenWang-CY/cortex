"""The place "Days": all of them, or the one that somebody opened."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Final

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QShowEvent
from PySide6.QtWidgets import QStackedLayout, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import ROOM
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.days.day import DayPage
from cortex.apps.desktop_shell.views.days.foot import Where, ask_where
from cortex.apps.desktop_shell.views.days.line import ruler
from cortex.apps.desktop_shell.views.days.list_page import ListPage
from cortex.apps.desktop_shell.views.days.model import LATEST, Days
from cortex.apps.desktop_shell.views.days.saying import about_days
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.now import (
    STARTING,
    Away,
    is_held,
    is_over,
    marked,
    this_moment,
    unheard,
)
from cortex.apps.desktop_shell.views.seen import Seen
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.realtime import GoalElsewhere
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.views import DaysView, DayView
from cortex.services.presentation.hours import day_of
from cortex.services.presentation.words import MINUTE_MS, Calendar


class DaysPage(QWidget):
    """Draws the days it is told, and asks for those it does not have.

    ``days_wanted`` has a date and asks for the days before it, or it is empty and asks for the
    latest. ``report_wanted`` has the date of the day that is open. Answers may come late,
    twice or never: each says itself what it is about. Nobody is asked while nobody can see the
    page, while Cortex is not there, or for what others would see.
    """

    SIZE: Final = ROOM
    """What the window should offer, and the least that all of it can live with."""
    LEAST: Final = (480, 420)

    days_wanted = Signal(str)
    report_wanted = Signal(str)
    export_wanted = Signal(str, str)
    """Where to, and "csv" or "json"."""
    said = Signal(object)
    """How a stretch of the day was: a ``SaidAct``. The days are told anew after it."""
    erase_wanted = Signal(str)
    """The day of this date, for good."""
    remedy_wanted = Signal(str)
    """While Cortex is not there: a ``Remedy``."""

    def __init__(
        self, *, calendar: Callable[[], Calendar], clock: Callable[[], int] = this_moment,
        where: Where = ask_where,
    ) -> None:
        """``clock`` tells the time in Unix milliseconds."""

        super().__init__()
        self._calendar, self._clock = calendar, clock
        self._days = Days()
        self._away: Away | None = STARTING
        """Until somebody says that Cortex is there."""
        self._held = False
        self._latest: DayView | None = None
        self._rev = -1

        self.list, self.day = ListPage(where), DayPage()
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self.list)
        self._stack.addWidget(self.day)
        for key in (QKeySequence(Qt.Key.Key_Escape), QKeySequence(QKeySequence.StandardKey.Back)):
            # Wherever the keyboard is in the window. It is deaf while no day is open.
            QShortcut(key, self.day, self._go_back)

        self.list.days.opened.connect(self.open_day)
        self.list.near_the_end.connect(self._ask_for_more)
        self.list.why.acted.connect(self._act)
        self.list.foot.wanted.connect(self.export_wanted)
        self.day.left.connect(self.close_day)
        self.day.how_it_was.said.connect(self.said)
        self.day.why.acted.connect(self._act)
        self.day.erase.wanted.connect(lambda: self.erase_wanted.emit(self.day.opened))
        for why in (self.list.why, self.day.why):
            why.remedy_wanted.connect(self.remedy_wanted)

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

    def apply_no_days(self) -> None:
        """Cortex was asked for days and could not read them. Nobody has to wait for that."""

        self._for_days.give_up()

    def apply_day(self, view: DayView) -> None:
        """Today goes on. The document of the day also says whether Cortex is paused, and
        whether others may see this screen."""

        if view.rev < self._rev:
            return
        self._latest, self._rev = view, view.rev
        self._held = is_held(view)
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
        unreadable: int = 0, elsewhere: tuple[GoalElsewhere, ...] = (), erasing: str = "",
    ) -> None:
        """What this Mac has kept of one day, how much of that it could not read, what the other Macs
        have told of it, and what goes if somebody erases it. With ``None`` or an ``error`` nobody
        could read any of it."""

        if date == self.day.opened and not self._days.watched:
            self._for_report.end()
            self.day.hear(None if error else reports, unreadable, elsewhere, erasing)
            self._draw()

    def apply_erased(self, day: str, stays: Sequence[str] = (), trouble: str = "") -> None:
        """This day is gone, except for what ``stays``, in sentences. Or it is not, and why. Whoever has
        gone back to all days meanwhile reads it there."""

        is_open = day == self.day.opened
        if not trouble:
            self._days.erase(day)
            if is_open:
                self._for_report.end()
                self.day.empty()
            self._ask(LATEST)
        if is_open:
            self.day.erase.hear(trouble or " ".join(["It is gone.", *stays]))
        else:
            name = self._calendar().long_date(date.fromisoformat(day))
            said = [f"{name} is still there.", trouble] if trouble else [f"{name} is gone.", *stays]
            self.list.foot.tell(" ".join(said))
        self._draw()

    def apply_export(self, path: str, trouble: str = "", incomplete: bool = False) -> None:
        """The file is there, or it is not. ``trouble`` is a sentence for the person."""

        self.list.foot.hear(path, trouble, incomplete)

    def apply_away(self, away: Away | None) -> None:
        """Why Cortex is not there, or ``None`` if it is. Once it is back, everything is asked
        anew."""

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
            # A day that was erased stays there for as long as somebody reads that it is gone.
            self.day.was_erased = False
        self._ask_for_all()

    def _ask_for_all(self) -> None:
        self._ask(LATEST)
        self._ask_for_report()
        self._draw()

    def _ask(self, before: str) -> None:
        if self._can_ask and self._days.ask(before):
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
        """To try once more, where nobody has answered."""

        if self.day.opened:
            self._ask_for_report()
            self._for_report.notice()
        else:
            self._ask(self._days.before or LATEST)
            self._for_days.notice()

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        """All of it, as it is at this moment. What is the same is not touched."""

        days, calendar, today = self._days, self._calendar(), self._today()
        days.turn_to(today, calendar)
        self.list.show_days(days.rows, ruler(days.rows, calendar))
        self.list.offer(f"Cortex days {today}" if self._away is None else "")
        self.list.why.say(about_days(
            self._away, any_days=bool(days.rows), more=days.before is not None, missing=days.missing,
            long=self._for_days.stage == "long", in_vain=days.in_vain,
        ))
        opened = days.day(self.day.opened) or self.day.last_seen
        if opened is not None:
            line = (
                unheard(opened.table) if self._away is not None
                else marked(opened.table, self._clock(), held=self._held)
            )
            self.day.show_day(
                opened, line, calendar, held=self._held, watched=days.watched, away=self._away,
                waits=self._for_report.stage,
            )
        else:
            # It was erased, or none is open.
            self.close_day()
        self.list.look_ahead()

    def _today(self) -> str:
        """The day that somebody is at, for as long as what Cortex has said of it holds."""

        now = self._clock()
        if self._latest is not None and not is_over(self._latest, now):
            return self._latest.day
        return day_of(now, self._calendar()).isoformat()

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

    def _go_back(self) -> None:
        """One step: from a question, or from what is said about a stretch, to the day, and from there
        to all days."""

        if not (self.day.erase.close_question() or self.day.how_it_was.close_it()):
            self.close_day()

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

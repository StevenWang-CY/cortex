"""The place "Days" in a window, with a daemon behind it and somebody at the Mac, for its tests."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.focus import Ring
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.days.page import DaysPage
from cortex.apps.desktop_shell.views.days.rows import DayRow
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.session_report import SessionReport
from cortex.libs.schemas.views import FindingAct
from cortex.tests.support.desktop import picture, place, pump
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.days_daemon import BERLIN, CALENDAR, FIRST, Daemon, back, moment

TODAY, YESTERDAY = back(0, 1)


def report(goal: str, hour: int = 9, day: str = TODAY) -> SessionReport:
    """Eight hours of one goal."""

    start = datetime.fromisoformat(day).replace(hour=hour, tzinfo=BERLIN)
    return SessionReport(
        session_id=f"{day} {hour}", start_time=start, end_time=start + timedelta(hours=8),
        duration_seconds=28_800, goal_title=goal,
    )


class Life:
    """What the page asks is noted, and answered when a test says so. Nor does time pass before:
    a busy machine must not turn a quick answer into a slow one."""

    def __init__(self, daemon: Daemon, *, size: tuple[int, int] = (860, 640)) -> None:
        self.daemon = daemon
        self.now = moment(FIRST, 17)
        self.questions: list[str] = []
        self.reports: list[str] = []
        self.files: list[tuple[str, str]] = []
        self.pressed: list[FindingAct] = []
        self.starts = 0
        self.where: Callable[[Path], str] = str
        """What somebody answers who is asked for a place and is offered one."""
        self.window = AppWindow("Test", size, (1, 1))
        self.other = Button("Elsewhere in the window")
        with patch.multiple(Waiting, SLOW_MS=3_600_000, LOST_MS=3_600_000):
            self.page = DaysPage(
                calendar=lambda: CALENDAR, now=lambda: self.now,
                where=lambda _over, proposed: self.where(proposed),
            )
        self.page.apply_running("running")
        whole = Column(self.window)
        whole.put(self.other)
        whole.put(self.page, takes_the_rest=True)
        self.page.days_wanted.connect(self.questions.append)
        self.page.report_wanted.connect(self.reports.append)
        self.page.export_wanted.connect(lambda path, kind: self.files.append((path, kind)))
        self.page.finding_pressed.connect(self.pressed.append)
        self.page.start_wanted.connect(self._start)

    def _start(self) -> None:
        self.starts += 1

    # -- Cortex ----------------------------------------------------------------

    def answer(self) -> None:
        """All that is asked, and all that is asked because of the answers."""

        while self.questions:
            self.page.apply_days(self.daemon.answer(self.questions.pop(0), now=self.now))
        pump()

    def tell_day(self, rev: int = 1, *, held: bool = False) -> None:
        """The document of the day, as it is at this moment."""

        self.page.apply_day(self.daemon.day(rev, now=self.now, held=held))
        pump()

    def others_look_on(self, rev: int, watched: bool = True) -> None:
        self.daemon.watched = watched
        self.tell_day(rev)

    def opened(self) -> Life:
        self.window.show()
        self.window.activateWindow()
        pump()
        self.answer()
        return self

    def to_the_end(self) -> Life:
        """Somebody scrolls until no more days come."""

        bar, before = self.page.list.page.verticalScrollBar(), 0
        while len(self.dates) > before:
            before = len(self.dates)
            bar.setValue(bar.maximum())
            self.answer()
        return self

    def takes_long(self) -> None:
        """Everybody who waits for an answer has noticed that they wait."""

        assert self.waiting
        for waiting in self.waiting:
            waiting.notice()

    def never_answers(self) -> None:
        """And now nobody expects one any more."""

        assert self.waiting
        for waiting in self.waiting:
            waiting.give_up()

    @property
    def waiting(self) -> list[Waiting]:
        return [waiting for waiting in self.page.findChildren(Waiting) if waiting.on]

    def back_after(self, erased: Daemon) -> None:
        """Somebody was at another place of the window, and has erased days there."""

        self.window.hide()
        pump()
        self.daemon = erased
        self.window.show()
        self.window.activateWindow()
        pump()
        self.answer()

    # -- somebody --------------------------------------------------------------

    def press(self, key: Qt.Key, *, times: int = 1) -> None:
        """Several ``times`` before anybody could see what came of the first."""

        for _ in range(times):
            QTest.keyClick(self.keyboard or self.window, key)
        pump()

    def click(self, date: str) -> None:
        QTest.mouseClick(self.row(date), Qt.MouseButton.LeftButton)
        pump()

    @property
    def keyboard(self) -> QWidget | None:
        """The part that has it, or will have it as soon as the window is in front again."""

        return self.window.focusWidget()

    @property
    def at(self) -> str:
        """The day in the list where the keyboard is, or nothing."""

        here = self.keyboard
        return here.date if isinstance(here, DayRow) else ""

    def row(self, date: str) -> DayRow:
        """One that can be seen."""

        return self.page.list.days.shown[date]

    @property
    def dates(self) -> list[str]:
        return [row.day.date for row in self.page.list.days.rows]

    @property
    def ringed(self) -> list[str]:
        """The days in the list around which there is a ring in the picture."""

        pump()
        page = self.page.list.page
        image, found = picture(page), []
        for date, row in self.page.list.days.shown.items():
            box = place(row, page)
            at = box.left() - Ring.GAP - 1, box.center().y()
            if image.rect().contains(*at) and image.pixelColor(*at) == palette_of(row).ink:
                found.append(date)
        return found

    @property
    def is_open(self) -> bool:
        return self.page.day.isVisible()

    @property
    def words(self) -> str:
        """Everything that can be read in the page now."""

        pump()
        return " / ".join(one.words for one in read(self.page))

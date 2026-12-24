"""The list of days. Each day is a button, and there are only as many buttons as can be seen."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from datetime import date
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QCursor,
    QEnterEvent,
    QFocusEvent,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.focus import Ring
from cortex.apps.desktop_shell.theme.metrics import GUTTER, SNUG
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.page import Page, bring_into_view
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.views.days import drawing
from cortex.apps.desktop_shell.views.days.line import Row
from cortex.apps.desktop_shell.views.keyboard import give_keyboard, is_by_key
from cortex.libs.schemas.views import Timetable

_RING: Final = Ring.GAP + Ring.THICK
_SIDE: Final = SNUG + _RING
"""So far from the edge of the window a row begins and ends. Around it there is room for the ring."""
_WAYS: Final = {
    Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp,
    Qt.Key.Key_Home, Qt.Key.Key_End,
}
_WEEKS: Final = GUTTER
"""Between two of them, as nothing else says where one begins."""
_NO_HOURS: Final = Timetable(start=0, end=1, spoken="")


class DayRow(Pressable):
    """The day that can be seen at one place of the list. Later it may be another."""

    reached = Signal()
    """The keyboard is here."""
    crossed = Signal()
    """The mouse has come here, or has gone."""

    def __init__(self, above: QWidget) -> None:
        super().__init__()
        self.setParent(above)
        self._row: Row | None = None
        self._hours = _NO_HOURS
        self._pointed_at = False
        # Whoever listens finds only those that can be seen. The keys go through all of them.
        self.setWhatsThis("Arrows go to other days.")

    @property
    def date(self) -> str:
        return self._row.day.date if self._row is not None else ""

    def show_day(self, row: Row | None, hours: Timetable) -> None:
        """Without a ``row`` it is not needed now, and keeps nothing of the day it had."""

        if row is self._row and hours == self._hours:
            return
        self._row, self._hours = row, hours
        self.setAccessibleName(row.spoken if row is not None else "")
        macs = [lane.label for lane in row.day.table.lanes] if row is not None else []
        show_whole(self, f"From the top: {', '.join(macs)}.", cut=len(macs) > 1)
        self.setVisible(row is not None)
        self.update()

    # -- the mouse ----------------------------------------------------------

    @property
    def hovered(self) -> bool:
        return self._pointed_at

    def point_at(self, there: bool) -> None:
        if there != self._pointed_at:
            self._pointed_at = there
            self.update()

    @called_by_qt
    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        super().enterEvent(event)
        self.crossed.emit()

    @called_by_qt
    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.crossed.emit()

    # -- the keyboard -------------------------------------------------------

    @called_by_qt
    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.reached.emit()

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Going to another day is for the list."""

        if event.key() in _WAYS:
            event.ignore()
        else:
            super().keyPressEvent(event)

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if self._row is None:
            return
        with QPainter(self) as painter:
            painter.translate(-_SIDE, 0)
            whole = QSize(self.width() + 2 * _SIDE, self.height())
            drawing.draw_row(painter, self, self._row, self._hours, whole, hovered=self.hovered)


class DayList(Group):
    """All days below one another, as high as they are: the page around it does the scrolling.

    Tab goes to the list, the arrows go from day to day, and Return opens one. A button that
    is scrolled out of sight is used for the day that comes into sight at the other end.
    """

    opened = Signal(str)

    def __init__(self, page: Page) -> None:
        super().__init__("Days")
        self.rows: tuple[Row, ...] = ()
        self._hours = _NO_HOURS
        self._high = drawing.height_of(1)
        self._tops: list[int] = []
        """Where each day begins."""
        self._page = page
        self._here = 0
        """The day where the keyboard is, or will be when it comes."""
        self.shown: dict[str, DayRow] = {}
        """The days that can be seen, by their dates, and that one."""
        self._spare: list[DayRow] = []
        bar = page.verticalScrollBar()
        bar.valueChanged.connect(self._lay_out)
        bar.rangeChanged.connect(self._lay_out)

    @property
    def here(self) -> str:
        return self.rows[self._here].day.date if self.rows else ""

    def show_rows(self, rows: Sequence[Row], hours: Timetable) -> None:
        """``hours`` are those at the head of the list. All days are drawn under them."""

        here, at, high = self.here, self.window().focusWidget(), self.sizeHint().height()
        held, by_key = isinstance(at, DayRow) and self.isAncestorOf(at), is_by_key(at)
        self.rows, self._hours = tuple(rows), hours
        self._high = drawing.height_of(max((len(row.line.lanes) for row in self.rows), default=1))
        self._tops = _below_each_other(self.rows, self._high)
        # If that day is gone, the keyboard goes on at the one before it.
        self._here = next((
            place for place, row in enumerate(self.rows) if row.day.date <= (here or row.day.date)
        ), max(0, len(self.rows) - 1))
        self._lay_out()
        if held and self.rows and at is not self.shown[self.here]:
            give_keyboard(self, by_key=by_key)
        present(self, bool(self.rows))
        if self.sizeHint().height() != high:
            self.updateGeometry()

    def go_to(self, date: str) -> None:
        """Be at this day, and have it in sight, for when somebody comes back from it."""

        self._be_at(date)
        button = self.shown.get(date)
        if button is not None:
            self._page.ensureWidgetVisible(button, 0, _RING)

    def _be_at(self, date: str) -> None:
        place = next((place for place, row in enumerate(self.rows) if row.day.date == date), None)
        if place is not None and place != self._here:
            self._here = place
            self._lay_out()

    # -- the buttons --------------------------------------------------------

    def _lay_out(self, *_: int) -> None:
        """Have one for each day that can be seen, in the order in which they are read out."""

        view = self._page.viewport()
        top = -self.mapTo(view, QPoint(0, 0)).y()
        seen = range(max(0, bisect_right(self._tops, top) - 1), bisect_left(self._tops, top + view.height()))
        places = sorted({*seen, self._here} if self.rows else set())
        wanted = {self.rows[place].day.date: place for place in places}
        free = self._spare + [button for date, button in self.shown.items() if date not in wanted]
        self.shown = {
            date: self.shown.get(date) or (free.pop() if free else self._another()) for date in wanted
        }
        self._spare = free
        for button in free:
            button.show_day(None, _NO_HOURS)
        for day, button in self.shown.items():
            place = wanted[day]
            button.show_day(self.rows[place], self._hours)
            button.setGeometry(_SIDE, self._tops[place], self.width() - 2 * _SIDE, self._high)
            # As in any list, Tab stops at one of them.
            tab = place == self._here
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus if tab else Qt.FocusPolicy.ClickFocus)
        if self.rows:
            self.setFocusProxy(self.shown[self.here])
        there = [child for child in self.children() if child in self.shown.values()]
        if there != list(self.shown.values()):
            for button in self.shown.values():
                button.raise_()
        self._point()

    def _another(self) -> DayRow:
        button = DayRow(self)
        # Later it may be another day.
        button.clicked.connect(lambda: self.opened.emit(button.date))
        button.reached.connect(lambda: self._be_at(button.date))
        button.crossed.connect(self._point)
        return button

    def _point(self) -> None:
        """Find the day under the mouse. When the page is scrolled that is another one, and Qt
        does not say so before the mouse moves."""

        over = self.childAt(self.mapFromGlobal(QCursor.pos())) if self.underMouse() else None
        for button in (*self.shown.values(), *self._spare):
            button.point_at(button is over)

    # -- layout -------------------------------------------------------------

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, self._tops[-1] + self._high if self._tops else 0)

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(drawing.LEAST, self.sizeHint().height())

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._lay_out()

    # -- the keyboard -------------------------------------------------------

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """From day to day. At either end a key is for the page."""

        last, leaf = len(self.rows) - 1, max(1, self._page.viewport().height() // self._high - 1)
        ways: dict[int, int] = {
            Qt.Key.Key_Down: self._here + 1, Qt.Key.Key_Up: self._here - 1,
            Qt.Key.Key_PageDown: self._here + leaf, Qt.Key.Key_PageUp: self._here - leaf,
            Qt.Key.Key_Home: 0, Qt.Key.Key_End: last,
        }
        place = min(max(0, ways.get(event.key(), self._here)), last)
        if place == self._here:
            event.ignore()
            return
        self._be_at(self.rows[place].day.date)
        give_keyboard(self, by_key=True)
        bring_into_view(self.shown[self.here])


def _below_each_other(rows: Sequence[Row], high: int) -> list[int]:
    """The newest day is on top. So a week ends under its first day, and there it stands apart."""

    tops: list[int] = []
    before = None
    for row in rows:
        week = date.fromisoformat(row.day.date).isocalendar()[:2]
        tops.append(tops[-1] + high + (0 if week == before else _WEEKS) if tops else 0)
        before = week
    return tops


__all__ = ["DayList", "DayRow"]

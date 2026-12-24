"""All days: the hours at the head, the days below them, and what can be done with them at the foot."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from typing import Final

from PySide6.QtCore import QRectF, QSize, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import GUTTER, SNUG
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.timetable import Hours
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.views.days.drawing import Columns
from cortex.apps.desktop_shell.views.days.finding import FindingLine
from cortex.apps.desktop_shell.views.days.foot import Foot, Where
from cortex.apps.desktop_shell.views.days.line import Row
from cortex.apps.desktop_shell.views.days.missing import Missing
from cortex.apps.desktop_shell.views.days.rows import DayList
from cortex.apps.desktop_shell.views.edge import Edge
from cortex.libs.schemas.views import Tick, Timetable
from cortex.services.presentation.words import HOUR_MS

_HOUR: Final = face("hour")
_NO_HOURS: Final = Timetable(start=0, end=1, spoken="")


class ListPage(QWidget):
    """Shows what it is told, and says when somebody comes near the end of it."""

    near_the_end = Signal()

    def __init__(self, where: Where) -> None:
        super().__init__()
        self.page = Page(bottom=GUTTER)
        self.days = DayList(self.page)
        self.finding, self.head = FindingLine(then=self.days), _Head()
        self.why = Missing(then=self.days)
        """Why there are no days, or no more of them."""
        self.edge, self.foot = Edge(self.page), Foot(where, then=self.days)
        self.page.column.put(self.days)
        self.page.column.put(self.why, GUTTER, side=GUTTER)
        column = Column(self)
        column.put(self.finding)
        column.put(self.head)
        column.put(self.page, takes_the_rest=True)
        column.put(self.edge)
        column.put(self.foot)
        self.page.verticalScrollBar().valueChanged.connect(self.look_ahead)
        self.page.verticalScrollBar().rangeChanged.connect(self.look_ahead)

    def show_days(self, rows: Sequence[Row], hours: Timetable, quiet: Sequence[Tick]) -> None:
        """All days under the same ``hours``, those that are ``quiet`` in ink."""

        self.days.show_rows(rows, hours)
        self.head.show_hours(hours, quiet)
        present(self.head, bool(rows))

    def offer(self, name: str) -> None:
        """All of them as a file of this name. Without one there is none to be had."""

        self.foot.offer(name if self.days.rows else "")
        present(self.edge, not self.foot.isHidden())

    def look_ahead(self, *_: int) -> None:
        """Nobody should come to the end before the days after it are there."""

        bar, seen = self.page.verticalScrollBar(), self.page.viewport().height()
        if self.isVisible() and self.days.sizeHint().height() - bar.value() - seen < seen:
            self.near_the_end.emit()


class _Head(QWidget):
    """The hours, over the lines of all days. They stay when the days are scrolled."""

    _HEIGHT: Final = 40
    _APART: Final = 5
    """Two hours need so much between them."""

    def __init__(self) -> None:
        super().__init__()
        self._table = _NO_HOURS
        self._quiet: tuple[Tick, ...] = ()
        self._inked: list[Tick] = []
        self.hours = Hours(self._table)
        self.hours.setParent(self)

    def show_hours(self, table: Timetable, quiet: Sequence[Tick]) -> None:
        """``quiet`` are set in ink, whether the others have a name there or not."""

        if (table, tuple(quiet)) != (self._table, self._quiet):
            self._table, self._quiet = table, tuple(quiet)
            self._arrange()
            self.update()

    def _arrange(self) -> None:
        """Find room for the names: first for those in ink, then for the others beside them."""

        table = self._table
        there = [tick for tick in self._quiet if table.start <= tick.at <= table.end]
        ends = [there[0], there[-1]] if there else []
        self._inked = next((some for some in (there, ends) if not self._touch(some)), there[:1])
        others, every = list(table.ticks), 2 * HOUR_MS
        while self._touch(others):
            every *= 2
            others = [tick for tick in others if tick.at % every == 0]
        self.hours.set_table(table.model_copy(update={"ticks": tuple(
            tick for tick in others if not any(self._touch([tick, inked]) for inked in self._inked)
        )}))

    def _touch(self, ticks: Sequence[Tick]) -> bool:
        return any(one.intersects(other) for one, other in pairwise(map(self._box, ticks)))

    def _box(self, tick: Tick) -> QRectF:
        """Around the name of an hour, with the room it needs. The outermost stay inside."""

        columns, name = Columns.at(self.width()), typeset(tick.label, _HOUR)
        table = self._table
        x = columns.wide * (tick.at - table.start) / (table.end - table.start) - name.width / 2
        inside = min(max(0.0, x), columns.wide - name.width)
        return QRectF(columns.line + inside - self._APART / 2, 0, name.width + self._APART, self._HEIGHT)

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, self._HEIGHT)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        columns, high = Columns.at(self.width()), self.hours.sizeHint().height()
        self.hours.setGeometry(columns.line, self._HEIGHT - high - SNUG, columns.wide, high)
        self._arrange()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        columns, palette = Columns.at(self.width()), palette_of(self)
        with QPainter(self) as painter:
            wide = columns.right - columns.left
            painter.fillRect(columns.left, self.height() - 1, wide, 1, palette.rule)
            for tick in self._inked:
                left = self._box(tick).left() + self._APART / 2
                typeset(tick.label, _HOUR).draw(painter, left, self.hours.y(), palette.ink)


__all__ = ["ListPage"]

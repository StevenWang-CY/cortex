"""A week as lines: one for each day, and a stroke where it is quiet."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QPointF, QRect, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPaintEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import mix, palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.views.settings.week import (
    DAYS,
    HOURS,
    Place,
    Week,
    hour_in_words,
    is_quiet,
    span_at,
)
from cortex.services.presentation.words import Calendar

_HOUR: Final = face("hour")
_DAY: Final = face("label")
_WRITTEN: Final = (0, 24, 12, 6, 18)
"""The hours that stand above the lines. Where there is no room for all, the first of them stay."""
_APART: Final = 8
_HEAD: Final = 26
"""For the hours, above the first day."""
ROW: Final = 28
_NAMES: Final = 96
"""For the days, at the left of the lines."""
_STROKE: Final = 5


class WeekLines(Group):
    """Draws a week, and knows where each hour of it is."""

    def __init__(self, what: str, week: Week, calendar: Callable[[], Calendar]) -> None:
        super().__init__(what)
        self._week = week
        self._calendar = calendar

    @property
    def week(self) -> Week:
        return self._week

    @property
    def pale(self) -> Place | None:
        """An hour that a press would draw."""

        return None

    @property
    def pointed_at(self) -> Place | None:
        """Which hours stand above the lines, besides the usual ones."""

        return None

    # -- layout -------------------------------------------------------------

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_NAMES + 440, _HEAD + len(DAYS) * ROW)

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(_NAMES + 8 * HOURS, self.sizeHint().height())

    @property
    def room(self) -> int:
        return self.width() - _NAMES - 1

    def _x(self, hour: float) -> float:
        return _NAMES + self.room * hour / HOURS

    def box(self, place: Place) -> QRect:
        """Where an hour of a day is."""

        day, hour = place
        left, right = math.floor(self._x(hour)), math.floor(self._x(hour + 1))
        return QRect(left, _HEAD + day * ROW, right - left, ROW)

    def at(self, point: QPointF) -> Place | None:
        """The hour at this point."""

        day = math.floor((point.y() - _HEAD) / ROW)
        hour = math.floor((point.x() - _NAMES) / self.room * HOURS)
        return (day, hour) if 0 <= day < len(DAYS) and 0 <= hour < HOURS else None

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, bottom = palette_of(self), self.height()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for hour in _WRITTEN:
                painter.fillRect(QRectF(math.floor(self._x(hour)), _HEAD - 4, 1, bottom - _HEAD + 4), palette.rule)
            self._write_hours(painter)
            for day, name in enumerate(DAYS):
                y = _HEAD + day * ROW + ROW // 2
                typeset(name.capitalize(), _DAY).draw(painter, 0, y + 5 - _DAY.baseline, palette.ink_2)
                painter.fillRect(QRectF(_NAMES, y, self.width() - _NAMES, 1), palette.lane)
                for begin, end in self._week.get(name, ()):
                    # It is agreed, and has not happened yet.
                    painter.fillRect(self._stroke(begin, end, y), palette.lane)
                if self.pale is not None and self.pale[0] == day and not is_quiet(self._week, self.pale):
                    hour = self.pale[1]
                    painter.fillRect(self._stroke(hour, hour + 1, y), mix(palette.ink, palette.paper, 0.3))

    def _stroke(self, begin: int, end: int, y: int) -> QRect:
        """It begins and ends on the lines between the hours. Midnight's own is covered, too."""

        left = math.floor(self._x(begin))
        right = self.width() if end == HOURS else math.floor(self._x(end))
        return QRect(left, y - _STROKE // 2, right - left, _STROKE)

    def _write_hours(self, painter: QPainter) -> None:
        """Those of the hour that is pointed at, and the usual ones wherever they leave room."""

        palette, calendar, taken = palette_of(self), self._calendar(), list[QRectF]()
        place = self.pointed_at
        if place is not None:
            begin, end = span_at(self._week, place) or (place[1], place[1] + 1)
            self._write(painter, self.from_to(begin, end), (begin + end) / 2, palette.ink, taken)
        for hour in _WRITTEN:
            words = calendar.of_day(hour)
            self._write(painter, words, hour, palette.ink_3, taken)

    def _write(
        self, painter: QPainter, words: str, hour: float, ink: QColor, taken: list[QRectF]
    ) -> None:
        """Words above an hour, unless something stands there already."""

        block = typeset(words, _HOUR)
        left = min(max(float(_NAMES), self._x(hour) - block.width / 2), self.width() - block.width)
        box = QRectF(left, 0, block.width, block.height)
        if not any(box.adjusted(-_APART, 0, _APART, 0).intersects(other) for other in taken):
            block.draw(painter, left, 0, ink)
            taken.append(box)

    def from_to(self, begin: int, end: int) -> str:
        calendar = self._calendar()
        return f"{hour_in_words(begin, calendar)} to {hour_in_words(end, calendar)}"


__all__ = ["ROW", "WeekLines"]

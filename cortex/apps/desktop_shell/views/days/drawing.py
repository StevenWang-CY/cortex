"""How one day of the list is drawn, and where everything in it stands."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPolygonF
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import GUTTER, MARK_RADIUS
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.typeset import typeset
from cortex.apps.desktop_shell.views.days.line import Row
from cortex.libs.design.timetable import Drawing, Frame, lay_out
from cortex.libs.schemas.views import Timetable

LEAST: Final = 320
"""Narrower than this, no line is left between the name and the total."""
NAME_AND_LINE: Final = 122
"""From the beginning of the names to the beginning of the lines, where there is room for it."""

_NAME: Final = face("row")
_DATE: Final = face("small")
_HEIGHT: Final = 61
_AIR: Final = 9
_RULE: Final = 1
_STROKE: Final = 2.7
"""Between that of a window and that of one of many beside each other."""
_OVER: Final = 6
"""How far the highlighter goes beyond a word."""


@dataclass(frozen=True, slots=True)
class Columns:
    """Name, line and total, from left to right. What stands above and beside the list keeps to them."""

    left: int
    line: int
    wide: int
    right: int

    @classmethod
    def at(cls, width: int) -> Columns:
        before, after = (NAME_AND_LINE, 92) if width >= 560 else (98, 70)
        line, right = GUTTER + before, width - GUTTER
        return cls(GUTTER, line, max(1, right - after - line), right)


def height_of(lanes: int) -> int:
    return max(_HEIGHT, math.ceil(_gap(lanes) * (lanes - 1)) + 40 + _RULE)


def _gap(lanes: int) -> float:
    """Between the lines of two Macs. Many of them stand closer together."""

    return 20 if lanes < 3 else max(8, 48 // lanes)


def draw_row(
    painter: QPainter, view: QWidget, row: Row, hours: Timetable, size: QSize, *, hovered: bool,
) -> None:
    """One day in a box of this size that begins where the painter is. ``hours`` are those at
    the head of the list."""

    palette, day, columns = palette_of(view), row.day, Columns.at(size.width())
    height = size.height() - _RULE
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillRect(columns.left, height, columns.right - columns.left, _RULE, palette.rule_2)
    _draw_line(painter, view, _drawing(row.line, hours, columns, height), columns, height)

    name = typeset(day.label, _NAME, columns.line - columns.left - _OVER, most=1)
    top = (height - _NAME.line - _DATE.line) // 2
    if row.is_today:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(palette.mark)
        wide = math.ceil(name.width) + 2 * _OVER
        painter.drawRoundedRect(
            QRectF(columns.left - _OVER, top - 1, wide, _NAME.line + 2), MARK_RADIUS, MARK_RADIUS
        )
    ink = palette.on_mark if row.is_today else palette.ink
    name.draw(painter, columns.left, top, ink, underlined=hovered)
    typeset(day.detail, _DATE).draw(painter, columns.left, top + _NAME.line, palette.ink_3)
    total = typeset(day.total, _NAME)
    total.draw(painter, columns.right - total.width, (height - _NAME.line) // 2, palette.ink)


def _draw_line(
    painter: QPainter, view: QWidget, drawing: Drawing, columns: Columns, height: int
) -> None:
    palette = palette_of(view)
    begin, end = columns.line, columns.line + columns.wide
    for x, _ in drawing.ticks:
        if begin + 1 < x < end - 1:
            painter.fillRect(QRectF(math.floor(x), _AIR, 1, height - 2 * _AIR), palette.rule_2)
    for y in drawing.lanes:
        painter.fillRect(QRectF(begin, math.floor(y), columns.wide, 1), palette.rule)
    painter.fillPath(_shape(drawing), palette.ink)


def _drawing(line: Timetable, hours: Timetable, columns: Columns, height: int) -> Drawing:
    """A day was told on hours of its own. Here it stands under those of the whole list."""

    lanes = len(line.lanes)
    gap = _gap(lanes)
    under = {"start": hours.start, "end": hours.end, "ticks": hours.ticks}
    return lay_out(line.model_copy(update=under), Frame(
        width=columns.line + columns.wide, left=columns.line,
        # In the middle of a pixel, as the line of the Mac is.
        top=math.floor((height - gap * (lanes - 1)) / 2) + 0.5, gap=gap, stroke=_STROKE,
    ))


def _shape(drawing: Drawing) -> QPainterPath:
    shape = QPainterPath()
    shape.setFillRule(Qt.FillRule.WindingFill)
    for body in drawing.bodies:
        shape.addPolygon(QPolygonF([QPointF(*point) for point in body]))
        shape.closeSubpath()
    return shape


__all__ = ["LEAST", "NAME_AND_LINE", "Columns", "draw_row", "height_of"]

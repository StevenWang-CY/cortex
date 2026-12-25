"""The line of a day on which somebody can press: each stretch of it is a button."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QEvent, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QHelpEvent, QKeyEvent, QMouseEvent, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QToolTip

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.focus import ring_of
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.timetable import Size, Timetable
from cortex.apps.desktop_shell.ui.tip import formatted
from cortex.libs.schemas.views import Part
from cortex.libs.schemas.views import Timetable as Table

_REACH: Final = 18
"""So far above and below the line a press still means it."""
_NEAR: Final = 4
"""So far beside a stretch a press still means it: some of them are two pixels long."""
_RING: Final[dict[Size, int]] = {"page": 7, "window": 3, "small": 0}
"""Half the height of a stretch for the keyboard. The ring around it touches no words."""


class DayLine(Timetable):
    """``pressed`` tells which stretch, and a moment in it at which no other one is meant.

    The hand presses anywhere on the line at this Mac. For the keyboard the line is one stop: the
    arrows go from one stretch of which there is something to tell to the next, and Return
    presses. A pointer that rests reads what the line says there, also where nobody can say
    anything to that: such a stretch has no words, and is no button. A ring is above the line, and
    goes before it.
    """

    pressed = Signal(object, object)
    """A ``Part``, and Unix milliseconds."""
    passed = Signal()
    """Somebody has pressed beside all of them."""
    changed = Signal()
    """The line says something else than before."""

    def __init__(self, table: Table, size: Size, *, margin: int = 0, held: bool = False) -> None:
        super().__init__(table, size, margin=margin, held=held)
        self.stretches: list[Stretch] = []
        """In the order of time."""
        self._down: Part | None = None
        self._lay_stretches()

    def set_table(self, table: Table, *, held: bool = False) -> bool:
        news = super().set_table(table, held=held)
        if news:
            self._lay_stretches()
            self.changed.emit()
        return news

    @property
    def parts(self) -> tuple[Part, ...]:
        """All that can be pressed now."""

        return tuple(part for part in self._table.parts if part.words)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._lay_stretches()

    # -- the stretches ------------------------------------------------------

    def meant_at(self, moment: int) -> Part | None:
        """What a press at this moment is about."""

        return next((part for part in self.parts if part.start <= moment <= part.end), None)

    def _lay_stretches(self) -> None:
        """A button that is there stays, so that nobody loses the keyboard because a minute has
        passed."""

        half = _RING[self._size]
        placed = sorted(self.places(self.parts), key=lambda place: (place[0].start, place[0].end))
        while len(self.stretches) > len(placed):
            gone = self.stretches.pop()
            gone.hide()
            gone.deleteLater()
        for index, (part, begin, end, y) in enumerate(placed):
            if index == len(self.stretches):
                self.stretches.append(Stretch(self))
            box = QRect(round(begin), round(y) - half, max(1, round(end - begin)), 2 * half)
            self.stretches[index].stand_for(part, box)
        self._let_tab_stop(self._stop())

    def _stop(self) -> Stretch | None:
        """Where the keyboard comes in: where it was last, or at the first of which there is
        something to tell."""

        told = [stretch for stretch in self.stretches if stretch.part.told]
        return next((stretch for stretch in told if stretch.is_the_stop), told[0] if told else None)

    def _let_tab_stop(self, at: Stretch | None) -> None:
        for stretch in self.stretches:
            stretch.is_the_stop = stretch is at

    def go(self, way: int) -> None:
        """One stretch on, or back."""

        told = [stretch for stretch in self.stretches if stretch.part.told]
        at = next((index for index, stretch in enumerate(told) if stretch.is_the_stop), 0) + way
        if 0 <= at < len(told):
            self._let_tab_stop(told[at])
            told[at].setFocus(Qt.FocusReason.TabFocusReason)

    def stop_near(self, moment: int) -> Stretch | None:
        """Have the keyboard come in at the stretch that is nearest to this moment, if there is one."""

        told = [stretch for stretch in self.stretches if stretch.part.told]
        nearest = min(told, key=lambda one: max(one.part.start - moment, moment - one.part.end, 0), default=None)
        self._let_tab_stop(nearest)
        return nearest

    def press(self, part: Part) -> None:
        """By the keyboard: at a moment at which this one is meant, and not one that lies in it."""

        edges = sorted({part.start, part.end, *(
            edge for other in self.parts for edge in (other.start, other.end)
            if part.start < edge < part.end
        )})
        middles = [(one + other) // 2 for one, other in zip(edges, edges[1:], strict=False)]
        self.pressed.emit(part, next((at for at in middles if self.meant_at(at) == part), part.start))

    # -- with the hand ------------------------------------------------------

    def _under(self, point: QPointF, parts: tuple[Part, ...]) -> tuple[Part, QRect] | None:
        """Which of these stretches is at this point, and where it is."""

        places = [
            (part, begin, end, y) for part, begin, end, y in self.places(parts)
            if abs(point.y() - y) <= _REACH
        ]
        for near in (0, _NEAR):
            for part, begin, end, y in places:
                if begin - near <= point.x() <= end + near:
                    return part, QRect(round(begin), round(y) - _REACH, round(end - begin) + 1, 2 * _REACH)
        return None

    def _moment(self, x: float, part: Part) -> int:
        first, last = self.drawing().hours
        at = self._table.start + (x - first) / max(1, last - first) * (self._table.end - self._table.start)
        return min(max(part.start, round(at)), part.end)

    @called_by_qt
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() is not Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        ring_of(self).leave()
        under = self._under(event.position(), self.parts)
        self._down = under[0] if under is not None else None
        event.accept()

    @called_by_qt
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() is not Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        down, self._down = self._down, None
        under = self._under(event.position(), self.parts)
        part = under[0] if under is not None else None
        if part is not None and part == down:
            self.pressed.emit(part, self._moment(event.position().x(), part))
        elif part is None and down is None:
            self.passed.emit()

    @called_by_qt
    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent) and event.type() is QEvent.Type.ToolTip:
            on_a_ring = any(box.contains(event.pos()) for _, box in self._when_it_spoke())
            under = None if on_a_ring else self._under(QPointF(event.pos()), self._table.parts)
            if under is not None:
                part, box = under
                QToolTip.showText(event.globalPos(), formatted(part.said), self, box)
                return True
        return super().event(event)


class Stretch(Pressable):
    """One stretch, for the keyboard and for those who listen. There is nothing to see of it but the
    ring around it, and the hand goes past it."""

    def __init__(self, line: DayLine) -> None:
        super().__init__()
        self.setParent(line)
        self._line = line
        self.part = Part(start=0, end=0, said="")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, False)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.is_the_stop = False
        self.clicked.connect(lambda: line.press(self.part))

    def stand_for(self, part: Part, box: QRect) -> None:
        self.part = part
        self.setAccessibleName(part.said)
        self.setGeometry(box)
        self.show()

    @property
    def is_the_stop(self) -> bool:
        return self.focusPolicy() is Qt.FocusPolicy.StrongFocus

    @is_the_stop.setter
    def is_the_stop(self, it_is: bool) -> None:
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if it_is else Qt.FocusPolicy.ClickFocus)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """The line under it is all there is to see."""

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        way = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(Qt.Key(event.key()))
        if way is None:
            super().keyPressEvent(event)
        else:
            self._line.go(way)


__all__ = ["DayLine", "Stretch"]

"""How parts stand to one another: below, and beside.

Qt's own layouts keep the gaps around a part that is hidden, know nothing of
baselines, and leave a text no room for the tails of its letters.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget, QWidgetItem

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import TIGHT


def present(part: QWidget, there: bool) -> None:
    """Show a part or take it out of its place.

    One that has no place yet would open a window of its own. It is shown
    together with whatever it is put in.
    """

    if there and part.parentWidget() is None:
        part.setAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide, False)
    else:
        part.setVisible(there)


def room_beside(words: float, width: float, between: float) -> float:
    """How wide something may be that stands beside ``words`` of this width.

    As wide as they leave it when they stand in one line, and always 45 of 100.
    """

    return max(0.45 * width, width - between - words)


class _Part(QWidgetItem):
    """It has its place from the moment it is added. Qt shows it, and would count it, one turn later."""

    @called_by_qt
    def isEmpty(self) -> bool:  # noqa: N802
        part = self.widget()
        return part is None or (
            part.isHidden() and part.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
        )


@dataclass(slots=True)
class _Cell:
    item: QLayoutItem
    gap: int = 0
    side: int = 0
    takes_the_rest: bool = False
    far: bool = False

    def height(self, width: int) -> int:
        if self.item.hasHeightForWidth():
            return self.item.heightForWidth(self._of(width))
        return self.item.sizeHint().height()

    def tail(self, width: int) -> int:
        """What hangs below the last line of a text. It may reach into the gap."""

        tail = getattr(self.item.widget(), "tail", None)
        return tail(self._of(width)) if callable(tail) else 0

    def _of(self, width: int) -> int:
        """So much of it a part takes that may not be wider than somebody has said."""

        return min(width, self.item.maximumSize().width())


class _Arrangement(QLayout):
    """What a layout has to do whatever it arranges.

    It remembers what its parts have answered until one of them changes. Of layouts
    inside one another, each would otherwise ask all those inside it again, several
    times over.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        self._cells: list[_Cell] = []
        self._heights: dict[int, int] = {}
        self._natural: int | None = None
        self._least: QSize | None = None
        super().__init__(parent) if parent is not None else super().__init__()
        self.setContentsMargins(0, 0, 0, 0)

    @called_by_qt
    def invalidate(self) -> None:
        """A part has changed. Qt tells the layouts around this one only later, one by one."""

        super().invalidate()
        widget = self.parentWidget()
        while widget is not None:
            layout = widget.layout()
            if isinstance(layout, _Arrangement):
                layout._forget()
            widget = None if widget.isWindow() else widget.parentWidget()
        self._forget()

    def _forget(self) -> None:
        self._heights.clear()
        self._natural = self._least = None
        for cell in self._cells:
            if isinstance(cell.item, _Arrangement):
                cell.item._forget()

    def _take_in(self, part: QWidget | QLayout) -> QLayoutItem:
        if isinstance(part, QLayout):
            self.addChildLayout(part)
            return part
        self.addChildWidget(part)
        return _Part(part)

    def _seen(self) -> list[_Cell]:
        return [cell for cell in self._cells if cell.takes_the_rest or not cell.item.isEmpty()]

    @called_by_qt
    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        self._cells.append(_Cell(item))
        self.invalidate()

    @called_by_qt
    def count(self) -> int:
        return len(self._cells)

    @called_by_qt
    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._cells[index].item if 0 <= index < len(self._cells) else None

    @called_by_qt
    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._cells.pop(index).item if 0 <= index < len(self._cells) else None

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    @called_by_qt
    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        """It can grow sideways if one of its parts can. Qt takes that for granted of any layout."""

        grows = any(cell.item.expandingDirections() & Qt.Orientation.Horizontal for cell in self._seen())
        return Qt.Orientation.Horizontal if grows else Qt.Orientation(0)

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        if width not in self._heights:
            self._heights[width] = self._height(width)
        return self._heights[width]

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        """As wide as it is when nothing has to break."""

        if self._natural is None:
            self._natural = self._width()
        return QSize(self._natural, self.heightForWidth(self._natural))

    @called_by_qt
    def minimumSize(self) -> QSize:  # noqa: N802
        if self._least is None:
            self._least = self._smallest()
        return self._least

    # -- what each arrangement has to say -----------------------------------

    def _height(self, width: int) -> int:
        raise NotImplementedError

    def _width(self) -> int:
        raise NotImplementedError

    def _smallest(self) -> QSize:
        raise NotImplementedError


class Column(_Arrangement):
    """Parts below one another, each as wide as the column.

    A gap belongs to the part below it, and goes when that part is hidden.
    Gaps count from line to line, as in a browser.
    """

    def __init__(
        self, parent: QWidget | None = None, *, side: int = 0, top: int = 0, bottom: int = 0
    ) -> None:
        """``side`` is kept free to the left and right of every part that does not say otherwise."""

        super().__init__(parent)
        self._side = side
        self.setContentsMargins(0, top, 0, bottom)

    def put(
        self, part: QWidget | QLayout, gap: int = 0, *, side: int | None = None,
        takes_the_rest: bool = False,
    ) -> None:
        """Add a part. One that ``takes_the_rest`` is as high as there is room left."""

        self._cells.append(_Cell(
            self._take_in(part), gap, self._side if side is None else side, takes_the_rest
        ))
        self.invalidate()

    def set_gap(self, part: QWidget | QLayout, gap: int) -> None:
        """Another one before a part that is in here."""

        for cell in self._cells:
            if part in (cell.item, cell.item.widget()) and cell.gap != gap:
                cell.gap = gap
                self.invalidate()

    def set_parts(self, parts: Sequence[QWidget]) -> None:
        """Hold these and no others, one directly under the other, in this order. So does whoever
        listens hear them: macOS reads the parts of a widget as Qt has them, the last raised last."""

        if [cell.item.widget() for cell in self._cells] != list(parts):
            self._cells = [_Cell(self._take_in(part), side=self._side) for part in parts]
            for part in parts:
                part.raise_()
            self.invalidate()

    def push(self) -> None:
        """What follows stands at the bottom."""

        self.put(QWidget(), takes_the_rest=True)

    def _width(self) -> int:
        margins = self.contentsMargins()
        widest = max((cell.item.sizeHint().width() + 2 * cell.side for cell in self._seen()), default=0)
        return widest + margins.left() + margins.right()

    def _smallest(self) -> QSize:
        margins, cells = self.contentsMargins(), self._seen()
        width = max((cell.item.minimumSize().width() + 2 * cell.side for cell in cells), default=0)
        height = sum(cell.gap + cell.item.minimumSize().height() for cell in cells)
        return QSize(width + margins.left() + margins.right(), height + margins.top() + margins.bottom())

    def _height(self, width: int) -> int:
        margins, y = self.contentsMargins(), 0
        width -= margins.left() + margins.right()
        cells = self._seen()
        for cell in cells:
            room = width - 2 * cell.side
            least = cell.item.minimumSize().height() if cell.takes_the_rest else cell.height(room)
            y += cell.gap + least - cell.tail(room)
        tail = cells[-1].tail(width - 2 * cells[-1].side) if cells else 0
        return margins.top() + y + max(tail, margins.bottom())

    @called_by_qt
    def setGeometry(self, box: QRect) -> None:  # noqa: N802
        super().setGeometry(box)
        cells, margins = self._seen(), self.contentsMargins()
        spare = max(0, box.height() - self.heightForWidth(box.width()))
        takers = sum(cell.takes_the_rest for cell in cells)
        y = box.top() + margins.top()
        box = box.adjusted(margins.left(), 0, -margins.right(), 0)
        for cell in cells:
            room = box.width() - 2 * cell.side
            y += cell.gap
            if cell.takes_the_rest:
                part = spare // takers
                spare, takers = spare - part, takers - 1
                height = cell.item.minimumSize().height() + part
            else:
                height = cell.height(room)
            cell.item.setGeometry(QRect(box.left() + cell.side, y, room, height))
            y += height - cell.tail(room)


class Bar(_Arrangement):
    """Parts beside one another, on one baseline.

    What finds no room goes to the next line. ``far`` parts stand at the right
    end, and one that can grow, such as an open question, takes what is left.
    """

    BETWEEN: Final = 18
    BELOW: Final = 4

    def __init__(self, parent: QWidget | None = None, *, between: int = BETWEEN) -> None:
        super().__init__(parent)
        self._between = between

    def put(self, part: QWidget, *, far: bool = False) -> None:
        self._cells.append(_Cell(self._take_in(part), far=far))
        self.invalidate()

    def _width(self) -> int:
        widths = [cell.item.sizeHint().width() for cell in self._seen()]
        return sum(widths) + self._between * max(0, len(widths) - 1)

    def _smallest(self) -> QSize:
        least = [cell.item.minimumSize() for cell in self._seen()]
        return QSize(
            max((size.width() for size in least), default=0),
            max((size.height() for size in least), default=0),
        )

    def _height(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), place=False)

    @called_by_qt
    def setGeometry(self, box: QRect) -> None:  # noqa: N802
        super().setGeometry(box)
        self._arrange(box, place=True)

    def _lines(self, width: int) -> list[list[tuple[_Cell, int]]]:
        lines: list[list[tuple[_Cell, int]]] = []
        used = width
        for cell in self._seen():
            wanted = min(width, cell.item.sizeHint().width())
            if not lines or used + self._between + wanted > width:
                lines.append([])
                used = -self._between
            lines[-1].append((cell, wanted))
            used += self._between + wanted
        return lines

    def _arrange(self, box: QRect, *, place: bool) -> int:
        y = 0
        for line in self._lines(box.width()):
            spare = box.width() - sum(width for _, width in line) - self._between * (len(line) - 1)
            growing = next((
                cell for cell, _ in line
                if cell.item.expandingDirections() & Qt.Orientation.Horizontal
            ), None)
            standing = [(cell, width, cell.height(width), _baseline(cell)) for cell, width in line]
            above = max((base for *_, base in standing if base is not None), default=0)
            below = max((high - base for *_, high, base in standing if base is not None), default=0)
            height = max(above + below, *(high for *_, high, _ in standing))
            above += (height - above - below) // 2
            if place:
                x = box.left()
                for cell, width, high, base in standing:
                    if cell is growing:
                        width, spare = width + spare, 0
                    if cell.far:
                        x, spare = x + spare, 0
                    top = (height - high) // 2 if base is None else above - base
                    cell.item.setGeometry(QRect(x, box.top() + y + top, width, high))
                    x += width + self._between
            y += height + self.BELOW
        return max(0, y - self.BELOW)


class Beside(_Arrangement):
    """Words, and at the right what belongs to them: a switch, a button, a fact.

    The words break into lines before the other part gives in. What finds no room
    beside them goes below, and has the whole width there.
    """

    BETWEEN: Final = 16
    BELOW: Final = TIGHT
    """Room for the ring around a control, which would else run through the words."""

    def __init__(
        self, parent: QWidget, words: QWidget | QLayout, part: QWidget | None, *,
        line: int | None = None,
    ) -> None:
        """``line`` is the baseline of the words, if the part is to stand on it, as other words do.

        Without it the part stands in the middle.
        """

        super().__init__(parent)
        self._cells = [_Cell(self._take_in(one)) for one in (words, part) if one is not None]
        self._line = line

    def _width(self) -> int:
        widths = [cell.item.sizeHint().width() for cell in self._seen()]
        return sum(widths) + self.BETWEEN * max(0, len(widths) - 1)

    def _smallest(self) -> QSize:
        margins, least = self.contentsMargins(), [cell.item.minimumSize() for cell in self._seen()]
        return QSize(
            max((size.width() for size in least), default=0),
            max((size.height() for size in least), default=0) + margins.top() + margins.bottom(),
        )

    def _height(self, width: int) -> int:
        margins, places = self.contentsMargins(), self._places(width)
        return margins.top() + max((box.bottom() + 1 for box in places), default=0) + margins.bottom()

    @called_by_qt
    def setGeometry(self, box: QRect) -> None:  # noqa: N802
        super().setGeometry(box)
        top = box.top() + self.contentsMargins().top()
        for cell, place in zip(self._seen(), self._places(box.width()), strict=True):
            cell.item.setGeometry(place.translated(box.left(), top))

    def _places(self, width: int) -> list[QRect]:
        cells = self._seen()
        if len(cells) < 2:
            return [QRect(0, 0, width, cell.height(width)) for cell in cells]
        words, part = cells
        wanted = part.item.sizeHint().width()
        if wanted > room_beside(words.item.sizeHint().width(), width, self.BETWEEN):
            above = words.height(width)
            return [QRect(0, 0, width, above), QRect(0, above + self.BELOW, width, part.height(width))]
        room = width - self.BETWEEN - wanted
        high, other = words.height(room), part.height(wanted)
        base = _baseline(part)
        if self._line is not None and base is not None:
            down = max(0, self._line - base)
        else:
            down = max(0, (high - other) // 2)
        return [
            QRect(0, max(0, (other - high) // 2) if self._line is None else 0, room, high),
            QRect(width - wanted, down, wanted, other),
        ]


def _baseline(cell: _Cell) -> int | None:
    found = getattr(cell.item.widget(), "baseline", None)
    return found if isinstance(found, int) else None


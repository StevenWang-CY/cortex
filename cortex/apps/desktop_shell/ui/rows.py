"""Lists: things to press, and settings with their controls."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QLabel, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import ground_of, palette_of
from cortex.apps.desktop_shell.theme.typeface import Role, face
from cortex.apps.desktop_shell.ui.arrange import Bar, Beside, Column, present, room_beside
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.stops import COLUMN, draw_stop
from cortex.apps.desktop_shell.ui.text import LiveText, Marked, Text
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset

_ROW: Final = face("row")
_SMALL: Final = face("small")
_LINE: Final = 1
_ABOVE: Final = 9
_BETWEEN: Final = 14
_HALF: Final = 4.5
"""Of the height of a small letter in a row."""


# -- things to press --------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Item:
    """One thing in a list. A changed one has a new id."""

    id: str
    title: str
    detail: str = ""
    opens: bool = True
    chosen: bool | None = None
    """It is something to be chosen, with a ring before it that is full once it is."""


class Entry(Pressable):
    """A name on the left, where it comes from on the right, a hairline above.

    All entries are one line high. What finds no room is under the pointer.
    """

    def __init__(self, item: Item) -> None:
        super().__init__(item.title)
        self.item: Final = item
        self.first = False
        self._before = 0 if item.chosen is None else COLUMN
        self._whole = ", ".join(part for part in (item.title, item.detail) if part)
        self.setAccessibleName(self._whole)
        if not item.opens:
            self.setEnabled(False)

    def _set(self) -> tuple[Block, Block]:
        """The name and the detail, as they are drawn at the present width."""

        title, wide = self.item.title, self.width() - self._before
        room = room_beside(natural_width(title, _ROW), wide, _BETWEEN)
        detail = typeset(self.item.detail, _SMALL, room, most=1)
        left = wide - detail.width - _BETWEEN if self.item.detail else wide
        return typeset(title, _ROW, left, most=1), detail

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        width = natural_width(self.item.title, _ROW) + _BETWEEN + natural_width(self.item.detail, _SMALL)
        return QSize(self._before + math.ceil(width), _LINE + _ROW.line + 2 * _ABOVE)

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(8 * _ROW.size, self.sizeHint().height())

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        show_whole(self, self._whole, cut=any(block.cut for block in self._set()))

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, top = palette_of(self), _LINE + _ABOVE
        title, detail = self._set()
        with QPainter(self) as painter:
            painter.fillRect(0, 0, self.width(), _LINE, palette.rule if self.first else palette.rule_2)
            if self.item.chosen is not None:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                middle = top + _ROW.baseline - _HALF
                draw_stop(painter, middle, palette.ink, ground_of(self), float(self.item.chosen))
            title.draw(painter, self._before, top, palette.ink, underlined=self.hovered)
            detail.draw(
                painter, self.width() - detail.width, top + _ROW.baseline - _SMALL.baseline,
                palette.ink if self.item.chosen else palette.ink_3,
            )


class Entries(QWidget):
    """What stays the same is not touched when the list changes."""

    picked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._column = Column(self)
        self.entries: list[Entry] = []
        self.hide()

    def set_items(self, items: Sequence[Item]) -> None:
        kept = {entry.item: entry for entry in self.entries}
        self.entries = [kept.pop(item) if item in kept else self._new(item) for item in items]
        for gone in kept.values():
            gone.hide()
            gone.deleteLater()
        for index, entry in enumerate(self.entries):
            entry.first = index == 0
        self._column.set_parts(self.entries)
        present(self, bool(items))

    def _new(self, item: Item) -> Entry:
        entry = Entry(item)
        entry.clicked.connect(lambda: self.picked.emit(item.id))
        return entry


# -- a thing with a name, and its control -----------------------------------


class Row(QWidget):
    """A setting, or a thing with a name: what it is, what about it, and its control."""

    def __init__(
        self, title: str, help: str = "", control: QWidget | None = None, *,
        role: Role = "body", marked: str = "",
    ) -> None:
        """``role`` is that of the title: "head" for a thing somebody has named.

        ``control`` may also be words: what the title is about. ``marked`` stands beside
        the title under the highlighter: "you are here".
        """

        super().__init__()
        self.title = Text(title, role, "ink")
        self.help = LiveText(help, "body", "ink_3")
        self.target = control.focusProxy() or control if control is not None else None
        """What is pressed here, or words beside the title."""
        self.mark = Marked(marked) if marked else None
        words = Column()
        words.put(self.title if self.mark is None else _beside(self.title, self.mark))
        words.put(self.help)
        row = Beside(self, words, control, line=self.title.baseline if isinstance(control, Text) else None)
        row.setContentsMargins(0, _LINE + 10, 0, 10)
        self._explain(title, help)

    def _explain(self, title: str, help: str) -> None:
        """Give the control the name and the help that others see beside it."""

        if self.target is None or isinstance(self.target, QLabel):
            return  # Words beside the title speak for themselves.
        if isinstance(self.target, Button):
            self.target.set_about(title)
        elif not self.target.accessibleName():
            self.target.setAccessibleName(title)
        self.target.setWhatsThis(help)

    def set_help(self, text: str) -> None:
        if self.help.tell(text):
            self._explain(self.title.text(), text)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.fillRect(0, 0, self.width(), _LINE, palette_of(self).rule_2)


def _beside(*words: Text) -> Bar:
    line = Bar(between=9)
    for part in words:
        line.put(part)
    return line

"""A machine's own text, letter for letter."""

from __future__ import annotations

from collections.abc import Collection
from itertools import groupby
from typing import Final

from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import TIGHT
from cortex.apps.desktop_shell.theme.palette import Ink, palette_of
from cortex.apps.desktop_shell.theme.typeface import Face
from cortex.apps.desktop_shell.ui.arrange import Column, present
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.typeset import Block, typeset

_FACE: Final = Face("mono", 11, 17)
_AT_ONCE: Final = 16


class Quoted(QWidget):
    """Set in the face of a terminal, between two hairlines, with every line of its own kept.

    A long text comes in pieces of some lines each. Qt draws only those that are in sight,
    so it scrolls as easily as a short one, and whoever listens can go from one to the next.
    """

    def __init__(self) -> None:
        super().__init__()
        self._column = Column(self, top=TIGHT, bottom=TIGHT)
        self.pieces: list[Text] = []

    def quote(self, text: str, new: Collection[int] | None = None) -> None:
        """``new`` lines, by their number from 0, stand out from those that somebody knows."""

        for piece in self.pieces:
            piece.hide()
            piece.deleteLater()
        self.pieces = []
        lines = text.split("\n")
        for stands_out, numbers in groupby(range(len(lines)), lambda at: new is None or at in new):
            whole = [lines[at] for at in numbers]
            for at in range(0, len(whole), _AT_ONCE):
                piece = _Piece("\n".join(whole[at : at + _AT_ONCE]), "ink" if stands_out else "ink_3")
                if new is not None and stands_out:
                    piece.setAccessibleName(f"New: {piece.text()}")
                self.pieces.append(piece)
        self._column.set_parts(self.pieces)

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        rule = palette_of(self).rule
        with QPainter(self) as painter:
            for y in (0, self.height() - 1):
                painter.fillRect(0, y, self.width(), 1, rule)


class _Piece(Text):
    def __init__(self, text: str, ink: Ink) -> None:
        super().__init__(ink=ink)
        self._face = _FACE
        self.setText(text)
        # An empty line is a line, too.
        present(self, True)

    def _set(self, width: int) -> Block:
        """As long as no line has to break, it is the same at every width, and set only once."""

        whole = typeset(self.text(), _FACE)
        return whole if whole.width <= width else super()._set(width)


__all__ = ["Quoted"]

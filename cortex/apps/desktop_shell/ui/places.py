"""Places to go, one of them the present one: shown by ink and weight, not by colour."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import Final

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme import focus
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import Face, face
from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset

_PLAIN: Final = face("row")
_HERE: Final = replace(_PLAIN, weight=620)
_DOWN: Final = 33
_ACROSS: Final = 30


class Place(Pressable):
    """One of several, like a radio button: Tab finds the present one, arrows the others.

    Its name stands in one line, ``before`` pixels from the left, and ends in
    three dots where it finds no room.
    """

    def __init__(self, name: str, height: int, *, heaviest: Face, before: int = 0) -> None:
        """``heaviest`` is the face it is as wide as, so that choosing it moves nothing."""

        super().__init__(name)
        self._size = QSize(before + math.ceil(natural_width(name, heaviest)), height)
        self._least = QSize(min(self._size.width(), before + 4 * heaviest.size), height)
        self._heaviest = heaviest
        self._before = before
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.toggled.connect(self._let_tab_stop)

    def _let_tab_stop(self, here: bool) -> None:
        """Qt itself sees to that only once somebody has been in the list."""

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if here else Qt.FocusPolicy.ClickFocus)

    def be_here(self) -> None:
        """Become the present one without a press. A keyboard that is in the list goes along.

        From a place that is not the present one, Qt's arrows choose nothing.
        """

        before = self.window().focusWidget()
        self.setChecked(True)
        if isinstance(before, Place) and before.parentWidget() is self.parentWidget():
            by_key = focus.ring_of(self).around is before
            self.setFocus(Qt.FocusReason.TabFocusReason if by_key else Qt.FocusReason.OtherFocusReason)

    def set_in(self, face: Face) -> Block:
        """The name as it is drawn at the present width."""

        return typeset(self.words, face, max(1, self.width() - self._before), most=1)

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return self._size

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self._least

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        show_whole(self, self.words, cut=self.set_in(self._heaviest).cut)


class _Name(Place):
    def __init__(self, name: str, height: int) -> None:
        super().__init__(name, height, heaviest=_HERE)

    @property
    def baseline(self) -> int:
        return (self.sizeHint().height() - _PLAIN.line) // 2 + _PLAIN.baseline

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette, here = palette_of(self), self.isChecked()
        with QPainter(self) as painter:
            self.set_in(_HERE if here else _PLAIN).draw(
                painter, 0, self.baseline - _PLAIN.baseline,
                palette.ink if here or self.hovered else palette.ink_2,
            )


class Places(Group):
    """A list of them. ``chosen`` tells which one a person went to."""

    chosen = Signal(int)

    def __init__(self, names: Sequence[str], what: str, *, across: bool = False) -> None:
        """``what`` this is a list of, for those who listen. ``across``: beside one another."""

        super().__init__(what)
        self.places = [_Name(name, _ACROSS if across else _DOWN) for name in names]
        line = Bar(self, between=18) if across else Column(self)
        for index, place in enumerate(self.places):
            line.put(place)
            place.clicked.connect(lambda _=False, at=index: self._go(at))
        self.go(0)

    @property
    def baseline(self) -> int:
        return self.places[0].baseline

    @property
    def here(self) -> int:
        return self._here

    def go(self, index: int) -> None:
        """Show another place as the present one. Tells nobody."""

        self._here = index
        self.places[index].be_here()

    def _go(self, index: int) -> None:
        if index != self._here:
            self._here = index
            self.chosen.emit(index)

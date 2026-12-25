"""A goal in the largest letters. A press on it is how one changes it."""

from __future__ import annotations

import math
from typing import Final

from PySide6.QtCore import QSize
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QSizePolicy

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.palette import palette_of
from cortex.apps.desktop_shell.theme.typeface import Role, face
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.tip import show_whole
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset
from cortex.apps.desktop_shell.views.today.model import QUESTION

_LEAD: Final = face("lead")


class Headline(Pressable):
    """A goal, or the question what it is. What needs more than two lines of the largest letters
    is a paragraph, and set smaller."""

    def __init__(self) -> None:
        super().__init__(QUESTION)
        # Left alone, a button is as high as one line of its words.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    @property
    def goal(self) -> str:
        return "" if self.words == QUESTION else self.words

    def show_goal(self, goal: str) -> None:
        self.setText(goal or QUESTION)
        # Help is read out after the words. A description macOS may read in their place.
        self.setWhatsThis("Change the goal" if goal else "Set a goal")
        self._tell_the_rest()

    def set_in(self, width: int) -> Block:
        """The words as they are drawn at this width."""

        return typeset(self.words, face(self._role_at(width)), width, most=4, even=True)

    @property
    def role(self) -> Role:
        """How large the letters are at the present width."""

        return self._role_at(self.width())

    def _role_at(self, width: int) -> Role:
        return "lead" if len(typeset(self.words, _LEAD, width, even=True).lines) < 3 else "title"

    def _tell_the_rest(self) -> None:
        show_whole(self, self.words, cut=self.set_in(self.width()).cut)

    # -- layout -------------------------------------------------------------

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        block = self.set_in(width)
        return block.height + block.tail

    def tail(self, width: int) -> int:
        """What hangs below the last line. It may reach into the gap to the next part."""

        return self.set_in(width).tail

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(math.ceil(natural_width(self.words, _LEAD)), _LEAD.line)

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(4 * _LEAD.size, _LEAD.line)

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._tell_the_rest()

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = palette_of(self)
        ink = palette.ink if self.goal or self.hovered else palette.ink_3
        with QPainter(self) as painter:
            self.set_in(self.width()).draw(painter, 0, 0, ink, underlined=self.hovered and bool(self.goal))


__all__ = ["Headline"]

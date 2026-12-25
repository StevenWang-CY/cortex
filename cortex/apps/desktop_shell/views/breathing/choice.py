"""A switch and its name, at the right edge of the breathing screen."""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any, Final

from PySide6.QtCore import QObject, QPoint, QRect, Qt
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import Ink
from cortex.apps.desktop_shell.views.breathing.large import LargeSwitch, LargeText

_WIDTH: Final = 200


class Choice(QObject):
    """Off until somebody wants it. What was on the last time is on again.

    Its parts lie on the screen itself, so that the pointer goes through the words.
    """

    def __init__(self, screen: QWidget, name: str, kept: MutableMapping[str, Any], key: str) -> None:
        """``key`` is under what the preferences keep it."""

        super().__init__(screen)
        self._screen, self._kept, self._key = screen, kept, key
        self.name = self._words(name, "ink_2")
        self.switch = LargeSwitch()
        self.switch.setParent(screen)
        self.switch.setAccessibleName(name)
        self.switch.clicked.connect(self._press)

    def _words(self, text: str, ink: Ink) -> LargeText:
        words = LargeText(text, "label", ink)
        words.setParent(self._screen)
        words.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        return words

    # -- on or off ---------------------------------------------------------

    def begin(self) -> None:
        """The screen opens."""

        # Qt's settings may give back a word for what was a yes.
        on = str(self._kept.get(self._key, False)).lower() == "true"
        self.switch.setChecked(on)
        self.turn(on)

    def _press(self, on: bool) -> None:
        self._kept[self._key] = on
        self.turn(on)

    def turn(self, on: bool) -> None:
        """From now on it is wanted, or not any more."""

        raise NotImplementedError

    # -- the picture -------------------------------------------------------

    def put_away(self) -> None:
        self.name.hide()
        self.switch.hide()

    def bring_back(self) -> None:
        self.name.show()
        self.switch.show()

    def place(self, corner: QPoint, share: float) -> QRect:
        """``corner`` is where the line of the name ends. Says where that is, all of it."""

        self.name.grow(share)
        self.switch.grow(share)
        wide, size = round(_WIDTH * share), self.switch.sizeHint()
        line = QRect(corner.x() - wide, corner.y() - self.name.baseline, wide, self.name.sizeHint().height())
        self.name.setGeometry(line)
        self.switch.setGeometry(QRect(
            QPoint(corner.x() - size.width(), line.center().y() - size.height() // 2), size
        ))
        return line

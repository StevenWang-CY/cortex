"""Buttons. One in a view may be filled; everything else is text that can be pressed."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Final, Literal

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BUTTON_HEIGHT, BUTTON_RADIUS, MARK_RADIUS
from cortex.apps.desktop_shell.theme.motion import SLOW_MS
from cortex.apps.desktop_shell.theme.palette import mix, palette_of
from cortex.apps.desktop_shell.theme.typeface import face
from cortex.apps.desktop_shell.ui.arrange import present
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset

ButtonKind = Literal["main", "plain", "marked", "stop"]

_PRESS: Final = face("press")
_MARKED: Final = replace(_PRESS, weight=600)


class Button(Pressable):
    """``main`` names the effect and is filled with ink: at most one in a view, and none where
    nothing waits to be done.

    ``marked`` has the highlighter behind it: what it says can still be undone.
    ``stop`` destroys something. ``plain`` is everything else.

    A label too long for its place breaks into lines. It says what will happen,
    so none of it may be missing. Without words a button is not there.
    """

    def __init__(self, text: str, kind: ButtonKind = "plain") -> None:
        self._waiting = self._about = ""
        self._waits = self._stays = False
        """It shows that somebody waits. And: the keyboard goes nowhere from here just now."""
        self._soon: QTimer | None = None
        super().__init__(text)
        self.kind: ButtonKind
        self.set_kind(kind)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)

    def set_kind(self, kind: ButtonKind) -> None:
        """The same act may be what a view waits for at one time, and one of several at another."""

        self.kind = kind
        self._side = {"main": 15, "marked": 9}.get(kind, 0)
        self._height = 26 if kind == "marked" else BUTTON_HEIGHT
        self._face = _MARKED if kind == "marked" else _PRESS
        self.updateGeometry()
        self.update()

    # -- what is read out ---------------------------------------------------

    def set_about(self, thing: str) -> None:
        """What it is about, for those who do not see beside what it stands.

        Of several buttons with the word "Unlink", each then has its own name. A sentence goes on
        with the word on the button.
        """

        self._about = thing.rstrip(".")
        self._name()

    def setText(self, text: str) -> None:  # noqa: N802
        if not text or not self.text():
            present(self, bool(text))
        super().setText(text)
        self._name()

    def _name(self) -> None:
        self.setAccessibleName(
            f"{self._about}, {self._said}" if self._about else self._waiting if self._waits else ""
        )

    # -- waiting ------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """Pressed, and not yet answered."""

        return self.signalsBlocked()

    def set_busy(self, busy: bool, text: str = "") -> None:
        """Hear nothing until the answer is there. That holds at once, and nobody sees or hears it
        before they would notice the wait: a button that changed for a moment would blink.
        ``text`` says then what is being done."""

        waiting = text if busy else ""
        if (busy, waiting) == (self.busy, self._waiting):
            return
        self.blockSignals(busy)
        self._waiting = waiting
        if self._soon is None:
            self._soon = QTimer(self, singleShot=True, interval=SLOW_MS)
            self._soon.timeout.connect(self.notice)
        if not busy:
            self._soon.stop()
            self._show(False)
        elif self._waits:
            self._show(True)
        elif not self._soon.isActive():
            self._soon.start()

    def notice(self) -> None:
        """It has become a wait."""

        if self.busy:
            self._show(True)

    def _show(self, waits: bool) -> None:
        """Those who listen hear that it cannot be pressed. The keyboard waits here all the same:
        it would go to the neighbour, and nobody has chosen that."""

        self._waits = waits
        self._stays = True
        self.setEnabled(not waits)
        self._stays = False
        self._name()
        self.updateGeometry()
        self.update()

    @called_by_qt
    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        return self._stays or super().focusNextPrevChild(forward)

    # -- layout -------------------------------------------------------------

    @property
    def _said(self) -> str:
        return (self._waiting if self._waits else "") or self.words

    def _set_in(self, width: int) -> Block:
        return typeset(self._said, self._face, max(1, width - 2 * self._side))

    @property
    def baseline(self) -> int:
        """Of the first line."""

        return (self._height - self._face.line) // 2 + self._face.baseline

    @called_by_qt
    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    @called_by_qt
    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._height - self._face.line + self._set_in(width).height

    @called_by_qt
    def sizeHint(self) -> QSize:  # noqa: N802
        width = natural_width(self._said, self._face)
        return QSize(math.ceil(width) + 2 * self._side, self._height)

    @called_by_qt
    def minimumSizeHint(self) -> QSize:  # noqa: N802
        whole = self.sizeHint()
        return QSize(min(whole.width(), 2 * self._side + 4 * self._face.size), whole.height())

    # -- drawing ------------------------------------------------------------

    @called_by_qt
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            colour = self._ground(painter)
            block = self._set_in(self.width())
            y = (self.height() - block.height) // 2
            ready = self.hovered
            block.draw(painter, self._side, y, colour, underlined=self.kind == "stop" and ready)

    def _ground(self, painter: QPainter) -> QColor:
        """Paint what is behind the words, and return their colour."""

        palette, box = palette_of(self), QRectF(self.rect())
        filled = {"main": BUTTON_RADIUS, "marked": MARK_RADIUS}.get(self.kind)
        if not self.isEnabled():
            if filled is not None:
                painter.setPen(QPen(palette.rule, 1))
                painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), filled, filled)
            return palette.ink_3
        painter.setPen(Qt.PenStyle.NoPen)
        if self.kind == "main":
            share = 0.76 if self.isDown() else 0.88 if self.hovered else 1.0
            painter.setBrush(mix(palette.ink, palette.paper, share))
            painter.drawRoundedRect(box, BUTTON_RADIUS, BUTTON_RADIUS)
            return palette.paper
        if self.kind == "marked":
            painter.setBrush(palette.mark)
            painter.drawRoundedRect(box, MARK_RADIUS, MARK_RADIUS)
            if self.hovered:
                painter.fillRect(box.adjusted(0, box.height() - 2, 0, 0), palette.on_mark)
            return palette.on_mark
        if self.kind == "stop":
            return palette.stop
        return palette.ink if self.hovered or self.isDown() else palette.ink_2

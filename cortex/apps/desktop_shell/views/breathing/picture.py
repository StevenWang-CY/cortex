"""Everything there is to see while somebody breathes, at any moment of the five minutes."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QResizeEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme import motion
from cortex.apps.desktop_shell.views.breathing.large import LargeButton, LargeText, share_of
from cortex.apps.desktop_shell.views.breathing.line import Line
from cortex.apps.desktop_shell.views.breathing.model import ABOUT, LASTS, WORDS, left, step, where
from cortex.apps.desktop_shell.views.breathing.night import Night
from cortex.apps.desktop_shell.views.breathing.second_line import SecondLine
from cortex.apps.desktop_shell.views.breathing.with_camera import WithCamera
from cortex.apps.desktop_shell.views.breathing.with_sound import Sound, WithSound
from cortex.apps.desktop_shell.views.keyboard import give_keyboard, is_by_key


class Picture(Night):
    """Every part of it is told how many seconds have passed since the first breath."""

    def __init__(self, kept: MutableMapping[str, Any], sound: Callable[[], Sound]) -> None:
        super().__init__("Breathing")
        self.setWhatsThis(f"{ABOUT} Escape ends it.")
        self.words = LargeText("", "lead", "ink", aloud=True)
        self.about = LargeText("", "row", "ink_2")
        self.line = Line()
        self.left = LargeText("", "label", "ink_2")
        for part in (self.words, self.about, self.line, self.left):
            part.setParent(self)
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.second_line = SecondLine(self)
        self.sound = WithSound(self, kept, sound)
        self.camera = WithCamera(self, kept)
        self._choices = (self.sound, self.camera)
        self.end = LargeButton("")
        self.end.setParent(self)
        self.camera.switch.toggled.connect(lambda on: None if on else self.second_line.wipe())
        self.show_first()

    # -- the moments -------------------------------------------------------

    def show_first(self) -> None:
        """Nobody has breathed yet."""

        self.still = motion.reduced()
        self.second_line.wipe()
        for choice in self._choices:
            choice.bring_back()
        self.words.tell(*WORDS[0])
        self.about.setText(ABOUT)
        self.end.setText("Stop, Esc")
        self._compose()

    def show_at(self, seconds: float) -> None:
        """How everything looks so many seconds after the first breath, or before it."""

        at = min(max(0.0, seconds), LASTS - 1e-6)
        place = where(step(at) if self.still else at)
        self.line.go_to(place)
        self.words.tell(*WORDS[place.way])
        for part in (self.second_line, *self._choices):
            part.show_at(seconds)
        self.left.tell(left(seconds))

    def show_last(self, said: str) -> None:
        """There is nothing left to do but to read this."""

        for choice in self._choices:
            if choice.switch.hasFocus():
                by_key = is_by_key(choice.switch)
                give_keyboard(self.end if by_key else self, by_key=by_key)
            choice.put_away()
        self.words.tell(said)
        self.about.setText("")
        self.left.tell("")
        self.end.setText("Close, Esc")
        self._compose()

    # -- where everything is -----------------------------------------------

    @called_by_qt
    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._compose()

    def _compose(self) -> None:
        """One thing in each corner, and the line through the middle, with room for a deep
        breath over and under it. All of it grows with the screen: one leans back from it."""

        width, height = self.width(), self.height()
        share = share_of(width, height)
        side, y = round(width * 0.05), round(height * 0.07)
        room = width - 2 * side
        for text, gap in ((self.words, 0), (self.about, round(10 * share))):
            text.grow(share)
            high = text.heightForWidth(room)
            text.setGeometry(side, y + gap, room, high)
            y += gap + high - text.tail(room)
        for choice, line in zip(self._choices, (self.words, self.about), strict=True):
            choice.place(QPoint(width - side, line.y() + line.baseline), share)
        high = round(min(height * 0.26, width * 0.18))
        self.line.grow(share)
        self.line.setGeometry(0, round(height * 0.47) - high // 2, width, high)
        self.second_line.lie_under(self.line, share)
        self.left.grow(share)
        self.end.grow(share)
        size, foot = self.end.sizeHint(), round(height * 0.945)
        self.end.setGeometry(width - side - size.width(), foot - size.height(), size.width(), size.height())
        self.left.setGeometry(
            side, self.end.y() + self.end.baseline - self.left.baseline,
            room - size.width() - side, self.left.sizeHint().height(),
        )

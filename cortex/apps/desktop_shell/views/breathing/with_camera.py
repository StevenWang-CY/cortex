"""Whether the camera looks on while somebody breathes, and what it tells."""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any, Final

from PySide6.QtCore import QPoint, QRect, Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views.breathing.choice import Choice
from cortex.apps.desktop_shell.views.breathing.model import about_the_pulse
from cortex.libs.schemas.realtime import Breath
from cortex.services.presentation.words import sentence

NAME: Final = "With the camera"
ABOUT: Final = (
    "Shows your own breath beside the line, and your pulse before and after."
    " The picture is gone a moment later."
)
_BEFORE: Final = 60.0
"""Seconds. What the pulse was at the beginning is known only if somebody looked by then."""


class WithCamera(Choice):
    """What it does is written under it for as long as it is off. Then one can see it."""

    wanted = Signal(bool)
    """The camera is wanted, or nobody needs it any more."""

    def __init__(self, screen: QWidget, kept: MutableMapping[str, Any]) -> None:
        super().__init__(screen, NAME, kept, "breathe_with_camera")
        self._looks = False
        self._at = self._since = 0.0
        self._refused = ""
        self._before: float | None = None
        self._after: float | None = None
        self.about = self._words(ABOUT, "ink_3")
        self._show()

    # -- what is wanted ----------------------------------------------------

    def begin(self) -> None:
        self._at = 0.0
        super().begin()

    def show_at(self, seconds: float) -> None:
        """So many since the first breath."""

        self._at = seconds

    def turn(self, on: bool) -> None:
        self._refused = ""
        self._before = self._after = None
        self._show()
        self._want(on)

    def let_go(self) -> bool:
        """Nobody breathes any more. Says whether the camera has looked on until now."""

        looked = self._looks
        self._want(False)
        return looked

    def _want(self, on: bool) -> None:
        if on != self._looks:
            self._looks = on
            if on:
                self._since = self._at
            self.wanted.emit(on)

    # -- what it tells -----------------------------------------------------

    @property
    def pulse(self) -> str:
        """What there is to say about it, once both are known."""

        return about_the_pulse(self._before, self._after) if self._since < _BEFORE else ""

    def hear(self, breath: Breath) -> None:
        """Its numbers, or why it is closed."""

        self._before = breath.pulse_before or self._before
        self._after = breath.pulse_after or self._after
        if breath.refused:
            self._refuse(breath.refused)

    def _refuse(self, why: str) -> None:
        """It was not opened, or had to close. The next time it is tried again."""

        self._looks = False
        self._refused = f"The camera is closed.\n{sentence(why)}"
        self.switch.setChecked(False)
        self._show()
        say(self.about, self.switch.whatsThis())

    # -- the picture -------------------------------------------------------

    def _show(self) -> None:
        about = self._refused or ABOUT
        self.about.setText("" if self.switch.isChecked() else about)
        self.about.resize(self.about.width(), self.about.heightForWidth(self.about.width()))
        self.switch.setWhatsThis(about.replace("\n", " "))

    def put_away(self) -> None:
        super().put_away()
        self.about.hide()

    def bring_back(self) -> None:
        super().bring_back()
        self._show()

    def place(self, corner: QPoint, share: float) -> QRect:
        line = super().place(corner, share)
        self.about.grow(share)
        self.about.move(line.left(), line.bottom() + round(4 * share))
        self.about.resize(line.width(), self.about.heightForWidth(line.width()))
        return line

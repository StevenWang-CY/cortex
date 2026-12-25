"""Whether one hears the breath as well, and how the sound keeps to the line."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, MutableMapping
from typing import Any, Final, Protocol

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.breathing.choice import Choice

logger = logging.getLogger(__name__)

NAME: Final = "With a sound"
_SLEPT: Final = 2.0
"""Seconds. Between two pictures there is never more than one, or the Mac has slept."""


class Sound(Protocol):
    def play_from(self, seconds: float) -> None: ...
    def stop(self) -> None: ...


class WithSound(Choice):
    """For those who close their eyes."""

    def __init__(self, screen: QWidget, kept: MutableMapping[str, Any], make: Callable[[], Sound]) -> None:
        super().__init__(screen, NAME, kept, "breathe_with_sound")
        self.switch.setWhatsThis("It swells as the line rises, and fades as it falls.")
        self._make = make
        self._sound: Sound | None = None
        self._at = math.inf
        """Seconds since the first breath, with the last picture. Never, if it does not play yet."""

    def turn(self, on: bool) -> None:
        """It begins with the next picture."""

        self.hush()
        if on:
            try:
                self._sound = self._make()
            except (ImportError, OSError):
                logger.warning("The breathing screen makes no sound", exc_info=True)
                self.switch.setChecked(False)

    def show_at(self, seconds: float) -> None:
        """From there on the sound goes by itself. But it stands still while the Mac sleeps, and
        the line does not. One would hear to breathe in, and see to breathe out."""

        if self._sound is None or seconds < 0:
            return
        if not 0 <= seconds - self._at < _SLEPT:
            self._sound.play_from(seconds)
        self._at = seconds

    def hush(self) -> None:
        if self._sound is not None:
            self._sound.stop()
        self._sound, self._at = None, math.inf

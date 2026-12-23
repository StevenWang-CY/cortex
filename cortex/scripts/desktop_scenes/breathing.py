"""The breathing screen at a few moments, on a few screens. It is night there, whatever the day."""

from __future__ import annotations

import math
from collections.abc import Iterator
from functools import partial

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.breathing.model import LASTS, where
from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen
from cortex.libs.schemas.realtime import Breath
from cortex.scripts.desktop_scenes import Scene

SMALLEST, USUAL, WIDE, UPRIGHT = (1024, 640), (1440, 900), (3440, 1440), (1080, 1920)
ON = {"breathe_with_camera": True}
CALL = Breath(over=True, refused="you are on a call")


def scenes() -> Iterator[Scene]:
    yield Scene("breathing, before the first breath", partial(_at, -1.0), view=True)
    yield Scene("breathing, in", partial(_at, 2.4), view=True)
    yield Scene("breathing, out", partial(_at, 157.1), view=True)
    yield Scene("breathing, almost over", partial(_at, 299.5), view=True)
    yield Scene("breathing, on the smallest screen", partial(_at, 7.0, SMALLEST), view=True)
    yield Scene("breathing, on a wide screen", partial(_at, 5.5, WIDE), view=True)
    yield Scene("breathing, on an upright screen", partial(_at, 5.5, UPRIGHT), view=True)
    yield Scene("breathing, with less motion", partial(_at, 6.2, still=True), view=True)
    yield Scene("breathing, with the camera", partial(_seen, 157.1), view=True)
    yield Scene("breathing, with the camera on the smallest screen", partial(_seen, 64.9, SMALLEST), view=True)
    yield Scene("breathing, the camera is closed", partial(_at, 12.0, told=CALL), view=True)
    yield Scene("breathing, after the last breath", _over, view=True)


def _at(
    seconds: float, size: tuple[int, int] = USUAL, told: Breath | None = None, *, still: bool = False
) -> QWidget:
    screen = BreathingScreen()
    screen.still = still
    if told:
        screen.camera.hear(told)
    screen.show_at(seconds)
    screen.resize(*size)
    return screen


def _seen(seconds: float, size: tuple[int, int] = USUAL) -> BreathingScreen:
    screen = BreathingScreen(dict(ON))
    screen.camera.begin()
    screen.second_line.hear(somebody(seconds - 0.5))
    screen.show_at(seconds)
    screen.resize(*size)
    return screen


def _over() -> QWidget:
    screen = _seen(LASTS)
    screen.camera.hear(Breath(over=True, pulse_before=76.2, pulse_after=69.8))
    screen.show_last(screen.camera.pulse)
    return screen


def somebody(until: float) -> Iterator[tuple[float, float | None]]:
    """How a person breathes along: a little late, never quite even, and not to be seen for the
    moment in which they sit up."""

    for moment in range(round(until * 15)):
        at = moment / 15
        level = where(max(0.0, at - 0.45 - 0.2 * math.sin(at / 7))).y
        height = (2 * level - 1) * (0.9 + 0.14 * math.sin(at / 11)) + 0.05 * math.sin(at * 1.7)
        yield at, None if 147.6 < at < 149.1 else height

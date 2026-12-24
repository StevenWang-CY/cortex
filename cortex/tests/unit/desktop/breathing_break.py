"""The breathing screen as its tests see it, with a clock that somebody moves by hand."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views.breathing.model import SIT_BACK
from cortex.apps.desktop_shell.views.breathing.screen import BreathingScreen
from cortex.libs.schemas.realtime import Breath, BreathPoint
from cortex.tests.support.reading import read

BEGAN = 1_000.0


class Sound:
    def __init__(self) -> None:
        self.told: list[str] = []
        self.places: list[float] = []

    def play_from(self, seconds: float) -> None:
        self.told.append("play")
        self.places.append(seconds)

    def stop(self) -> None:
        self.told.append("stop")


class Break:
    """The screen, a clock that stands still until it is moved, a sound nobody hears, and
    somebody who writes down when the camera is wanted. No camera is ever opened."""

    def __init__(self, kept: dict[str, object] | None = None) -> None:
        self.now = BEGAN
        self.sound = Sound()
        self.kept = {} if kept is None else kept
        self.screen = BreathingScreen(self.kept, sound=lambda: self.sound, clock=lambda: self.now)
        self.wanted: list[bool] = []
        self.screen.camera_wanted.connect(self.wanted.append)

    def run(self, *steps: Callable[[], object]) -> tuple[float, bool]:
        """Open it, and do one thing after the other while it is open. Closed at the end.

        What fails there would only be printed by Qt, and the screen would stay for ever.
        """

        waiting, wrong, over = list(steps), list[BaseException](), False

        def go_on() -> None:
            if over:
                return
            try:
                if waiting:
                    waiting.pop(0)()
                    QTimer.singleShot(0, go_on)
                else:
                    self.screen.close()
            except BaseException as error:
                wrong.append(error)
                self.screen.close()

        QTimer.singleShot(0, go_on)
        result = self.screen.run()
        over = True
        if wrong:
            raise wrong[0]
        return result

    def at(self, seconds: float) -> None:
        """So many seconds after the first breath."""

        self.now = BEGAN + SIT_BACK + seconds
        self.screen._go_on()

    def press(self, switch: QWidget) -> None:
        QTest.mouseClick(switch, Qt.MouseButton.LeftButton)

    # -- the camera --------------------------------------------------------

    def press_the_switch(self) -> None:
        self.press(self.screen.camera.switch)

    def breathes(self, moments: Iterable[tuple[float, float | None]]) -> None:
        """The camera tells how high the chest was, so many seconds after the first breath."""

        first = BEGAN + SIT_BACK
        self.screen.hear(Breath(points=[BreathPoint(at=first + at, height=height) for at, height in moments]))

    def tells(self, before: float | None = None, after: float | None = None, refused: str = "") -> None:
        """The last word of the camera, about the pulse and why it is closed."""

        self.screen.hear(Breath(over=True, pulse_before=before, pulse_after=after, refused=refused))


def words(window: QWidget) -> list[str]:
    return [one.words for one in read(window)]

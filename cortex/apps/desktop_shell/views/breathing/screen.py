"""One line over the whole screen that rises and falls, and a dot that runs along it."""

from __future__ import annotations

import math
from collections.abc import Callable, MutableMapping
from typing import Any, Final

from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QCursor,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QScreen,
)
from PySide6.QtWidgets import QApplication

from cortex.application.clock import SYSTEM_CLOCK
from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.text import say
from cortex.apps.desktop_shell.views import over_others
from cortex.apps.desktop_shell.views.breathing.awake import display_on
from cortex.apps.desktop_shell.views.breathing.model import LASTS, SIT_BACK, WORDS
from cortex.apps.desktop_shell.views.breathing.night import Others
from cortex.apps.desktop_shell.views.breathing.picture import Picture
from cortex.apps.desktop_shell.views.breathing.sound import BreathSound
from cortex.apps.desktop_shell.views.breathing.with_sound import Sound
from cortex.libs.schemas.realtime import Breath

_USUAL_MS, _QUICK_MS = 33, 16
"""Thirty pictures a second, and sixty on a screen that is so wide that the dot would jump. Each
costs the Mac the same, however little is new in it."""
_STILL_MS: Final = 2_000
"""A pointer that nobody has moved for so long is only in the way."""
_ANSWER: Final = 1.5
"""Seconds after the last breath, in which the camera may still tell the pulse."""
_READ: Final = 12.0
"""Seconds after the last breath, in which that can be read. One has to open one's eyes first."""


def _seconds() -> float:
    return SYSTEM_CLOCK.continuous_ns() / 1e9


class BreathingScreen(Picture):
    """Opens where somebody is, darkens the other screens, and can be left at any moment."""

    camera_wanted = Signal(bool)
    """Whoever hears this has the camera follow the person's breath, or lets go of it, and
    gives everything it tells to :meth:`hear`."""

    def __init__(
        self, kept: MutableMapping[str, Any] | None = None, *,
        sound: Callable[[], Sound] = BreathSound, clock: Callable[[], float] = _seconds,
    ) -> None:
        """``kept`` outlives the app: what was switched on the last time. ``clock`` counts seconds,
        also while the Mac sleeps: whoever has closed the lid has had their break."""

        super().__init__({} if kept is None else kept, sound)
        self._clock = clock
        self._loop: QEventLoop | None = None
        self._first_breath = self._goes_at = 0.0
        self._begun = self._completed = False
        self._others = Others(self)
        # What one hears goes with what one sees from the first moment.
        self.sound.switch.clicked.connect(self._go_on)
        self.camera.wanted.connect(self.camera_wanted)
        self.end.clicked.connect(self.close)
        self._pictures = QTimer(self, timerType=Qt.TimerType.PreciseTimer)
        self._pictures.timeout.connect(self._go_on)
        self._pointer = QTimer(self, singleShot=True, interval=_STILL_MS)
        self._pointer.timeout.connect(lambda: self.setCursor(Qt.CursorShape.BlankCursor))
        self.setMouseTracking(True)

    # -- opening and closing -----------------------------------------------

    def run(self) -> tuple[float, bool]:
        """Open it, and come back when it is closed. Says after how many seconds that was, and
        whether it was open to the end. While one is open there is no second one."""

        if self._loop is not None:
            return 0.0, False
        began = self._clock()
        self._first_breath = began + SIT_BACK
        self._begun = self._completed = False
        self.show_first()
        self._loop = QEventLoop()
        with over_others.given_back():
            try:
                self.sound.begin()
                self.camera.begin()
                self._open(QGuiApplication.screenAt(QCursor.pos()) or self.screen())
                with display_on("Breathing"):
                    self._loop.exec()
            finally:
                self._clear_away()
        return self._clock() - began, self._completed

    def _open(self, screen: QScreen) -> None:
        self.take(screen)
        self._others.darken()
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setFocus()
        self._go_on()
        self._listen_elsewhere()
        self.showFullScreen()

    @called_by_qt
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Every way out leads here: the last breath, the button, Escape, the end of Cortex."""

        super().closeEvent(event)
        if self._loop is not None:
            self._loop.quit()

    def _clear_away(self) -> None:
        self._loop = None
        self._listen_elsewhere()
        self._pictures.stop()
        self._pointer.stop()
        self.sound.hush()
        self.camera.let_go()
        self._others.light_up()
        self.hide()

    # -- Escape ------------------------------------------------------------

    @called_by_qt
    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() is QEvent.Type.ActivationChange:
            self._listen_elsewhere()

    def _listen_elsewhere(self) -> None:
        """Escape closes the screen also while another window of Cortex has the keyboard.

        A shortcut would not do that: where the other window has one of its own, Qt hears
        neither. And whoever listens to the whole program is asked about every single event, so
        it is done only for as long as it is of use.
        """

        running = QApplication.instance()
        assert running is not None
        if self._loop is not None and not self.isActiveWindow():
            running.installEventFilter(self)
        else:
            running.removeEventFilter(self)

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if not isinstance(event, QKeyEvent) or event.key() != Qt.Key.Key_Escape:
            return False
        # Qt asks first whether anybody wants the key more than those who have a shortcut for it.
        event.accept()
        if event.type() is QEvent.Type.KeyPress:
            self.close()
        return True

    # -- the time ----------------------------------------------------------

    def _go_on(self) -> None:
        """Show how far one is, and come back for the next picture."""

        seconds = self._clock() - self._first_breath
        if seconds >= LASTS:
            self._finish(seconds)
            return
        if seconds >= 0 and not self._begun:
            self._begun = True
            say(self.words, WORDS[0][1])
        self.show_at(seconds)
        wait = self._until_the_next(seconds)
        if not self._pictures.isActive() or wait != self._pictures.interval():
            self._pictures.start(wait)

    def _until_the_next(self, seconds: float) -> int:
        """Milliseconds. If nothing moves, or nobody can see it, one picture a second will do."""

        if seconds < 0:
            return math.ceil(-seconds * 1000)
        window = self.windowHandle()
        if self.still or window is None or not window.isExposed():
            return math.ceil((1 - seconds % 1) * 1000)
        return _USUAL_MS if self.line.smooth_for * 1000 >= _USUAL_MS else _QUICK_MS

    @called_by_qt
    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Whoever looks for the way out sees the pointer, and nobody else does."""

        super().mouseMoveEvent(event)
        self.unsetCursor()
        self._pointer.start()

    # -- the camera, and the end --------------------------------------------

    def hear(self, breath: Breath) -> None:
        """What the camera tells: how the person breathes, their pulse, or why it is closed.
        Once it is switched off or the screen has gone, that is nobody's business any more."""

        if self._loop is None or not self.camera.switch.isChecked():
            return
        self.second_line.hear((point.at - self._first_breath, point.height) for point in breath.points)
        self.camera.hear(breath)
        if self._completed:
            self._tell_the_pulse()

    def _finish(self, seconds: float) -> None:
        """The last breath is over. A camera that was on tells the pulse in a moment."""

        if not self._completed:
            self._completed = True
            self.sound.hush()
            self.show_at(LASTS)
            self._goes_at = LASTS + (_ANSWER if self.camera.let_go() else 0.0)
            self._tell_the_pulse()
        if seconds >= self._goes_at:
            self.close()
        else:
            self._pictures.start(math.ceil((self._goes_at - seconds) * 1000))

    def _tell_the_pulse(self) -> None:
        if self.camera.pulse:
            self._goes_at = LASTS + _READ
            self.show_last(self.camera.pulse)

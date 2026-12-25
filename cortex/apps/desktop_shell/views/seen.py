"""Whether somebody can see a part of a window. Being shown is not enough."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtGui import QWindow
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell import mac_native
from cortex.apps.desktop_shell.qt_calls import called_by_qt


class Seen(QObject):
    """``changed`` tells when a part comes into sight, and when it is gone.

    A window that is closed, put into the Dock, covered from edge to edge, on another
    desktop, behind a locked screen, or on a display that sleeps shows nothing to anybody, though Qt
    calls it visible. macOS knows that.
    """

    changed = Signal(bool)

    def __init__(self, part: QWidget) -> None:
        super().__init__(part)
        self._part = part
        self._below: QWindow | None = None
        self.now = False
        part.installEventFilter(self)
        self.destroyed.connect(mac_native.follow_sight(self._look_soon))

    @called_by_qt
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Expose):
            self._look_soon()
        return False

    def _look_soon(self) -> None:
        """Whoever tells of a change tells before it is so."""

        QTimer.singleShot(0, self, self.look)

    def look(self) -> None:
        window = self._part.window()
        below = window.windowHandle()
        if below is not None and below is not self._below:
            self._below = below
            below.installEventFilter(self)
        now = (
            self._part.isVisible() and below is not None and below.isExposed()
            and mac_native.is_in_sight(window)
        )
        if now is not self.now:
            self.now = now
            self.changed.emit(now)


__all__ = ["Seen"]

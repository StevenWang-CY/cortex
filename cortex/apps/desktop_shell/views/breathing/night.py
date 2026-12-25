"""A dark window over a whole screen, and one over each of the others."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeyEvent, QScreen
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views import over_others


class Night(AppWindow):
    """Dark from edge to edge."""

    def __init__(self, what: str = "") -> None:
        super().__init__(what, (720, 450), palette="night")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        # Other windows open in the middle. This one is told where to be.
        self._placed = True

    def fit(self) -> None:
        """It is as large as the whole screen it was given, and has no title bar."""

    @called_by_qt
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """There is no button to close it by."""

        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def take(self, screen: QScreen) -> None:
        self.setWindowState(Qt.WindowState.WindowNoState)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())


class Cover(Night):
    """Lies over everything on its screen, the menu bar too, and asks for nothing."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def _dress_native(self) -> None:
        super()._dress_native()
        over_others.cover(self)


class Others(QObject):
    """All screens but the one that ``window`` is on."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self.dark: list[Cover] = []
        self._wanted = False
        running = QApplication.instance()
        assert isinstance(running, QApplication)
        running.screenAdded.connect(self._look_again)
        running.screenRemoved.connect(self._look_again)

    def darken(self) -> None:
        self._wanted = True
        self._cover()

    def light_up(self) -> None:
        self._wanted = False
        self._cover()

    def _look_again(self) -> None:
        """Somebody has plugged a screen in or pulled one out. A moment later Qt moves the
        windows that were on it, and one of these would then lie over ``window``. Nobody may
        want it dark any more by then: a lid that opens after the last breath does both."""

        QTimer.singleShot(0, self, self._cover)

    def _cover(self) -> None:
        """One for each of the screens that are there now, if they are to be dark."""

        for night in self.dark:
            night.hide()
            night.deleteLater()
        self.dark.clear()
        if not self._wanted:
            return
        for screen in QGuiApplication.screens():
            if screen is not self._window.screen():
                night = Cover()
                night.take(screen)
                night.show()
                self.dark.append(night)

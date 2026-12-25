"""The window in which somebody reads what Claude would get about the suggestion on the card."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.views import RequestView

SIZE: Final = (660, 560)
LEAST: Final = (480, 420)


class RequestWindow(AppWindow):
    """It comes when somebody has pressed "Ask Claude", on whichever surface, and is gone when they
    close it, or when the answer is on the card.

    ``reads`` says about which suggestion somebody reads something here, by its name, and with no
    name that they do not any more.
    """

    reads = Signal(str)

    def __init__(self, store: Store) -> None:
        super().__init__("A request to Claude", SIZE, LEAST)
        self.request = RequestPage(store, in_a_window=True)
        self.request.changed.connect(self._follow)
        self.request.left.connect(self.close)
        Column(self).put(self.request, takes_the_rest=True)

    def hear(self, view: RequestView) -> None:
        """How a request about a suggestion stands. One that nobody reads here yet was asked for with a
        press on a card, so this comes forward with it."""

        asking, hidden = self.request.asking, not self.isVisible()
        if hidden and view.phase not in ("preparing", "shown", "nothing"):
            # Somebody has closed this meanwhile. What came of it is among what went.
            if view.about == asking.about and view.phase != "sending":
                asking.close()
            return
        another = view.about != asking.about
        if another:
            if view.phase == "gone":
                return
            asking.close()
            asking.about = view.about
        new = asking.view is None or view.id != asking.view.id
        self.request.apply(view)
        if another or hidden:
            self.reads.emit(view.about)
        if hidden or (new and self.isMinimized()):
            self._come_forward()

    def _come_forward(self) -> None:
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        self.request.take_keyboard(by_key=False)

    def lose(self) -> None:
        """Cortex has stopped, and nothing can go any more."""

        self.request.lose()

    def _follow(self) -> None:
        if not self.request.is_open:
            self.close()

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():
            self.reads.emit("")
            # Whoever closes it has read what is there, and nobody can send what nobody sees. An
            # answer that is still to come goes to the card.
            if self.request.is_open and self.request.asking.waits != "to send":
                self.request.close_request()


__all__ = ["RequestWindow"]

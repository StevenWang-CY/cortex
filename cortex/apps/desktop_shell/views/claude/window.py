"""The window in which somebody reads what Claude would get about the suggestion on the card."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.views import RequestView

SIZE: Final = (660, 720)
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
        self._store = store
        self.request = RequestPage(self._remember, in_a_window=True)
        self.request.changed.connect(self._follow)
        self.request.left.connect(self.close)
        Column(self).put(self.request, takes_the_rest=True)

    def _remember(self, kinds: Mapping[str, bool]) -> None:
        self._store.change("claude_kinds", dict(kinds))

    def hear(self, view: RequestView) -> None:
        """How the request about a suggestion stands. One that nobody has asked for here was asked
        for with a press elsewhere, so this comes forward with it."""

        page, asking = self.request, self.request.asking
        if view.rev <= asking.rev:
            return
        here = asking.view is not None and asking.view.id == view.id
        awaited = asking.expects and asking.about == view.about
        if here or awaited or view.phase not in ("preparing", "shown", "nothing"):
            page.apply(view)
            if not self.isVisible():
                self._let_go()
            return
        page.read(view, self._store.now.claude_kinds)
        self.reads.emit(view.about)
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        page.take_keyboard(by_key=False)

    def lose(self) -> None:
        """Cortex has stopped, and nothing can go any more."""

        self.request.withdraw()

    def _follow(self) -> None:
        if not self.request.is_open:
            self.close()

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():
            self.reads.emit("")
            self._let_go()

    def _let_go(self) -> None:
        """Whoever closes it has read what is there. An answer that is still to come goes to the
        card, and is among what went."""

        if self.request.is_open and self.request.asking.waits != "to send":
            self.request.close_request()


__all__ = ["RequestWindow"]

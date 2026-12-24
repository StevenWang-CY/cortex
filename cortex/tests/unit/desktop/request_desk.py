"""One request to Claude in a window, and a Cortex that writes down what it is asked, for its tests."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.libs.schemas.views import RequestView
from cortex.scripts.desktop_scenes.claude import KINDS, of_their_own
from cortex.tests.support.desktop import chain, pump
from cortex.tests.support.reading import read

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


class Desk:
    """The page in a window, and Cortex, which writes down what it is asked and answers when a test
    says so."""

    def __init__(
        self, width: int = 660, height: int = 640, kinds: Mapping[str, bool] = KINDS
    ) -> None:
        self.said: list[tuple[str, Any]] = []
        self.kinds = dict(kinds)
        """What may go along, as Settings has it."""
        self.page = RequestPage(self.kinds.update)
        self.page.left.connect(self.page.close_request)
        self.later = 0
        """So many milliseconds have gone by without anybody having waited."""
        self._rev = 0
        clock = self.page.asking.clock
        self.page.asking.clock = lambda: clock() + self.later
        for name in ("wanted", "sent", "agreed", "closed"):
            getattr(self.page, name).connect(lambda what, name=name: self.said.append((name, what)))
        self.window = AppWindow("Test", (width, height), (1, 1))
        Column(self.window).put(self.page, takes_the_rest=True)
        self.window.resize(width, height)
        self.window.show()
        self.window.activateWindow()
        pump()

    @property
    def deeds(self) -> list[str]:
        return [one[0] for one in self.said]

    @property
    def words(self) -> list[str]:
        return [one.words for one in read(self.window)]

    @property
    def phase(self) -> str:
        return self.page.asking.view.phase if self.page.asking.view is not None else ""

    def document(self, state: str = "shown", name: str = "a", **changed: Any) -> RequestView:
        """The next one that Cortex has to say."""

        self._rev += 1
        return of_their_own(state, rev=self._rev, id=f"ctx_{name * 40}", **changed)

    def tell(self, state: str = "shown", name: str = "a", **changed: Any) -> None:
        self.page.apply(self.document(state, name, **changed))
        pump()

    def reads(self, state: str = "shown", name: str = "a", *, example: bool = False, **changed: Any) -> None:
        """Somebody has asked for a request, has it before them, and has read it."""

        self.page.begin(self.kinds, example=example)
        self.tell(state, name, **changed)
        self.later += Asking.UNREAD_MS

    def sends(self) -> None:
        self.reads()
        self.press(self.page.acts.send)
        self.tell("on its way")

    def buttons(self) -> list[str]:
        """Those that can be pressed, as Tab comes to them."""

        return [part.words for part in chain(self.window) if isinstance(part, Button)]

    def press(self, button: Button) -> None:
        pump()
        assert button.isVisible(), "nobody can press what is not there, but a test can"
        QTest.mouseClick(button, LEFT)
        pump()


__all__ = ["LEFT", "NONE", "Desk"]

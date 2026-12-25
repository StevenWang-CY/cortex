"""One request to Claude in a window, and a Cortex that writes down what it is told, for its tests."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.views import RequestAct, RequestView
from cortex.scripts.desktop_scenes.claude import request
from cortex.tests.support.desktop import chain, pump
from cortex.tests.support.reading import read

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


class Desk:
    """The page in a window, and Cortex, which writes down what is pressed and answers when a test
    says so. ``about`` is a suggestion. Without one it is the example of Settings."""

    def __init__(self, width: int = 660, height: int = 560, *, about: str = "int_1") -> None:
        self.pressed: list[tuple[str, str]] = []
        """Each act, with the name of the request that it is about."""
        self.changed: list[dict[str, Any]] = []
        """What was changed in the settings."""
        self.store = Store(send=lambda letter: self.changed.append(letter["change"]))
        self.store.hear({"settings": {"claude": True}})
        self.page = RequestPage(self.store)
        self.page.asking.about = about
        self.page.left.connect(self.page.close_request)
        self.page.pressed.connect(self._write_down)
        self.later = 0
        """So many milliseconds have gone by without anybody having waited."""
        clock = self.page.asking.clock
        self.page.asking.clock = lambda: clock() + self.later
        self._rev = 0
        self.window: QWidget = self._window(width, height)
        self.window.show()
        self.window.activateWindow()
        pump()

    def _window(self, width: int, height: int) -> QWidget:
        window = AppWindow("Test", (width, height), (1, 1))
        Column(window).put(self.page, takes_the_rest=True)
        window.resize(width, height)
        return window

    def _write_down(self, act: RequestAct) -> None:
        assert act.about == self.page.asking.about
        self.pressed.append((act.act, act.id))

    @property
    def acts(self) -> list[str]:
        return [act for act, _ in self.pressed]

    @property
    def words(self) -> list[str]:
        return [one.words for one in read(self.window)]

    @property
    def phase(self) -> str:
        return self.page.asking.view.phase if self.page.asking.view is not None else ""

    def document(self, state: str = "shown", name: str = "a", **changed: Any) -> RequestView:
        """The next one that Cortex has to say."""

        self._rev += 1
        view = request(state)
        ours = {
            "rev": self._rev, "id": view.id and f"ask_{name * 40}", "about": self.page.asking.about,
        }  # fmt: skip
        return view.model_copy(update={**ours, **changed})

    def tell(self, state: str = "shown", name: str = "a", **changed: Any) -> None:
        self.page.apply(self.document(state, name, **changed))
        pump()

    def reads(self, state: str = "shown", name: str = "a", **changed: Any) -> None:
        """Somebody has asked for a request, has it before them, and has read it."""

        self.page.show_one()
        self.tell(state, name, **changed)
        self.later += Asking.UNREAD_MS

    def sends(self) -> None:
        self.reads()
        self.press(self.page.send)
        self.tell("on its way")

    def buttons(self) -> list[str]:
        """Those that can be pressed, as Tab comes to them."""

        return [part.words for part in chain(self.window) if isinstance(part, Button)]

    def press(self, button: Button) -> None:
        pump()
        assert button.isVisible(), "nobody can press what is not there, but a test can"
        QTest.mouseClick(button, LEFT)
        pump()

    def switches_the_code(self) -> None:
        pump()
        QTest.mouseClick(self.page.reading.code.target, LEFT)
        pump()


__all__ = ["LEFT", "NONE", "Desk"]

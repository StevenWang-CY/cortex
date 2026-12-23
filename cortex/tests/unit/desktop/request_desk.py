"""One request to Claude in a window, and a Cortex that writes down what it is asked, for its tests."""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.request import RequestView
from cortex.scripts.desktop_scenes.claude import CHOSEN, preview
from cortex.tests.support.desktop import chain, pump
from cortex.tests.support.reading import read

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


class Desk:
    """The view in a window, and Cortex, which writes down what it is asked."""

    def __init__(self, width: int = 660, height: int = 640, chosen: Collection[str] = CHOSEN) -> None:
        self.said: list[tuple[Any, ...]] = []
        self.kept: dict[str, Any] = {"may_go_to_claude": json.dumps(list(chosen))}
        self.view = RequestView(self.kept)
        self.later = 0
        """So many milliseconds have gone by without anybody having waited."""
        clock = self.view.asking.now
        self.view.asking.now = lambda: clock() + self.later
        self.view.preview_requested.connect(lambda letter: self.said.append(("prepare", letter)))
        self.view.confirmation_requested.connect(lambda name, phrase: self.said.append(("send", name, phrase)))
        self.view.cancellation_requested.connect(lambda name: self.said.append(("give back", name)))
        self.window = AppWindow("Test", (width, height), (1, 1))
        Column(self.window).put(self.view, takes_the_rest=True)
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
    def note(self) -> str:
        return self.view.acts.note.text()

    @property
    def phase(self) -> str:
        return self.view.asking.phase

    def reads(self, payload: dict[str, Any] | None = None) -> None:
        """Somebody has a request before them, and has read it."""

        self.view.begin()
        self.view.apply_preview(payload or preview())
        self.later += Asking.UNREAD_MS
        pump()

    def sends(self) -> None:
        self.reads()
        self.press(self.view.acts.send)

    def buttons(self) -> list[str]:
        """Those that can be pressed, as Tab comes to them."""

        return [part.words for part in chain(self.window) if isinstance(part, Button)]

    def press(self, button: Button) -> None:
        pump()
        assert button.isVisible(), "nobody can press what is not there, but a test can"
        QTest.mouseClick(button, LEFT)
        pump()


def anew(words: str) -> Desk:
    """Somebody has read one, its time was over, and they have asked for it once more."""

    desk = Desk()
    desk.reads(preview(seconds=60))
    desk.later += 60_000
    desk.view._tell_time()
    desk.press(desk.view.acts.show_it)
    desk.view.apply_preview(preview(words, seconds=200 + desk.later / 1000, name="b"))
    desk.later += Asking.UNREAD_MS
    pump()
    return desk

"""Somebody at the window of the first day, for its tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QWidget

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.progress import Progress
from cortex.apps.desktop_shell.views.setup.window import SetupWindow
from cortex.scripts.desktop_scenes.claude import stands
from cortex.scripts.desktop_scenes.programs import NOT_THERE, AtOnce, OneMac
from cortex.tests.support.desktop import parts, pump, shown
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.days_daemon import CALENDAR
from cortex.tests.unit.desktop.drawer import Drawer

NAMES = ["What it does", "Focus and strain", "Browser and editor", "Claude", "Another Mac"]


def files_in(home: Path) -> tuple[Path, Path]:
    """What was passed, and whether it is over."""

    return home / "config" / "onboarding_state.json", home / "storage" / ".onboarding_complete"


def used_before(home: Path) -> None:
    """Leave what Cortex 0.6 has left of somebody's first day."""

    kept, over = files_in(home)
    for file in (kept, over):
        file.parent.mkdir()
    kept.write_text(json.dumps({"completed_steps": ["accessibility", "camera", "extensions"], "version": 1}))
    over.write_text("completed\n")


class Day:
    """Somebody opens Cortex for the first time."""

    def __init__(
        self, home: Path, mac: OneMac | None = None, keys: Drawer | None = None, *,
        errands: Errands | None = None, show: bool = True, kept: dict[str, Any] | None = None,
        **settings: Any,
    ) -> None:
        """``kept``: what this app finds in its preferences."""

        self.sent: list[dict[str, Any]] = []
        self.ended: list[str] = []
        self.key_changed = 0
        self.remedies: list[str] = []
        self.says = "asked when it is wanted"
        """How it stands with Claude once somebody was asked about a key, by its name in the contract.
        Nothing, if that takes longer."""
        self.store = Store(kept, self.sent.append)
        self.store.hear({"settings": {"claude": False, **settings}})
        self.keys = keys or Drawer()
        self.programs = Programs(mac or OneMac({"chrome": NOT_THERE}), lambda _: None, errands=AtOnce())
        self.progress = Progress(*files_in(home))
        self.window = SetupWindow(
            self.progress, self.store, self.programs, self.keys, calendar=lambda: CALENDAR,
            errands=errands or AtOnce(), first=FirstLook({FirstLook.KEY: "an example"}),
        )
        self.window.finished.connect(self.ended.append)
        self.window.key_changed.connect(self._note_key)
        self.window.remedy_wanted.connect(self.remedies.append)
        if show:
            self.window.show()
            self.window.activateWindow()
            pump()

    def _note_key(self) -> None:
        self.key_changed += 1
        if self.says and self.store.running:
            self.hears(self.says)

    def hears(self, state: str, through: str = "") -> None:
        """Cortex says how it stands with Claude."""

        through = through or self.store.now.claude_through
        self.window.claude.apply(stands(state).model_copy(update={"through": through}))

    @property
    def is_open(self) -> bool:
        return shiboken6.isValid(self.window) and self.window.isVisible()

    @property
    def words(self) -> list[str]:
        return [one.words for one in read(self.window)]

    @property
    def here(self) -> str:
        return NAMES[self.window.here]

    def buttons(self) -> list[str]:
        """The two under the page."""

        both = (self.window.main, self.window.aside)
        return [button.words for button in both if button.isVisible() and button.isEnabled()]

    def press(self, words: str) -> None:
        pump()
        [found] = [part for part in parts(self.window) if isinstance(part, Button) and part.words == words]
        QTest.mouseClick(found, Qt.MouseButton.LeftButton)
        pump()

    @property
    def key_line(self) -> QLineEdit:
        return self.window.claude.key.line.line

    def go_to(self, name: str) -> None:
        QTest.mouseClick(self.window.route.stops[NAMES.index(name)], Qt.MouseButton.LeftButton)
        pump()

    def tab(self, times: int = 1) -> QWidget | None:
        for _ in range(times):
            QTest.keyClick(self.window.focusWidget() or self.window, Qt.Key.Key_Tab)
        return self.window.focusWidget()

    def come_back(self) -> None:
        """From the window of another program."""

        shown(QWidget())
        self.window.activateWindow()
        pump()

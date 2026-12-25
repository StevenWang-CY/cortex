"""The app as somebody has it, off the screen: its windows, and the real daemon beside them.

The daemon runs in its own thread with everybody in it, on ports of its own. Only the Mac
under it is played, and who sits at it. A test presses what a person would press and reads
what a person would read.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any, TypeVar

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QWidget

from cortex.application.clock import FakeClock
from cortex.apps.desktop_shell.app.life import Life, Outside
from cortex.apps.desktop_shell.views.setup import progress
from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard
from cortex.apps.desktop_shell.window import MainWindow
from cortex.libs.config.settings import APIConfig, CortexConfig, StorageConfig
from cortex.scripts.desktop_scenes.programs import NOT_THERE, OneMac
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.daemon import a_free_port
from cortex.tests.support.desktop import application, passes, pump, until
from cortex.tests.support.mac import Mac
from cortex.tests.support.programs import Browser, Editor, Tab
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.drawer import Drawer

T = TypeVar("T")

_DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")


class App:
    """``first`` is its first start on this Mac. With the ``clock`` of another one it is the same
    Mac, on which Cortex is opened again."""

    def __init__(
        self, folder: Path, patch: pytest.MonkeyPatch, *, first: bool = False,
        clock: FakeClock | None = None, make: Callable[[App], CortexDaemon] | None = None,
        keys: Drawer | None = None,
    ) -> None:  # fmt: skip
        application()
        over = folder / "first day is over"
        patch.setattr(progress, "progress_path", lambda: folder / "first day.json")
        patch.setattr(progress, "finished_path", lambda: over)
        if not first:
            folder.mkdir(parents=True, exist_ok=True)
            over.write_text("completed 2\n")
        self.folder = folder
        self.clock = clock or FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**12)
        self.api = APIConfig(port=a_free_port(), ws_port=a_free_port())
        self.config = CortexConfig(storage=StorageConfig(path=str(folder / "data")), api=self.api)
        self.keys = keys or Drawer()
        self.programs = OneMac({"chrome": NOT_THERE, "vscode": NOT_THERE})
        self.mac: Mac | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.is_over = False
        self.went_well: bool | None = None
        """How it ended: the exit code of the program follows from it."""
        self._make = make or self._the_real_one
        self.life = Life(
            Outside(
                self.config, QSettings(str(folder / "app.ini"), QSettings.Format.IniFormat),
                daemon=lambda: self._make(self), keys=self.keys, installed=self.programs,
                clock=self.clock.unix_ms,
            ),
            self._note_the_end,
        )

    def _the_real_one(self, _: App) -> CortexDaemon:
        """Called in the daemon's thread."""

        self.loop = asyncio.get_running_loop()
        self.mac = Mac(self.folder / "data", clock=self.clock, api=self.api)
        return self.mac.daemon

    def _note_the_end(self, well: bool) -> None:
        self.is_over, self.went_well = True, well

    # -- time, and the daemon's thread ---------------------------------------

    def begins(self) -> App:
        """Somebody opens it, and waits until Cortex is there."""

        self.life.begins()
        self.is_("running")
        return self

    def is_(self, running: str) -> None:
        until(lambda: self.life.engine.standing.running == running, 30)

    def there(self, work: Coroutine[Any, Any, T]) -> T:
        """Something happens in the daemon's thread. The windows live meanwhile."""

        assert self.loop is not None
        done = asyncio.run_coroutine_threadsafe(work, self.loop)
        until(done.done, 30)
        return done.result()

    def works(self, goal: str, minutes: int) -> None:
        """Somebody sits at this Mac for so long, and works on that."""

        mac = self.mac
        assert mac is not None
        self.window.today.goal_set.emit(goal)
        until(lambda: mac.parts.goals.title == goal)

        async def work() -> None:
            for _ in range(minutes):
                mac.parts.sessions.look()
                await mac.passes(60)
            mac.parts.sessions.look()

        self.there(work())

    def has_an_error_for_long(self) -> Browser:
        """The same one in the editor for as long as it takes, and then there is a card."""

        mac = self.mac
        assert mac is not None
        self.editor, self.browser = Editor(mac.clock, "/work/shop/parser.py"), Browser(mac.clock, _DOCS)
        self.there(mac.comes(self.editor))
        self.there(mac.comes(self.browser))
        self.there(mac.passes(60))
        self.editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
        self.there(mac.passes(8.5 * 60))
        until(lambda: self.card is not None and self.card.isVisible())
        # What was meant for the window behind it is no press on a button that has just come.
        self.there(mac.waits(1))
        return self.browser

    def goes(self) -> None:
        """Somebody quits, and waits until it is gone."""

        self.life.quit()
        until(lambda: self.is_over, 30)

    # -- what there is to see and to press -----------------------------------

    @property
    def window(self) -> MainWindow:
        [window] = [window for window in self.life.windows.built if isinstance(window, MainWindow)]
        return window

    @property
    def card(self) -> SuggestionCard | None:
        """Once there has been a suggestion."""

        cards = [window for window in self.life.windows.built if isinstance(window, SuggestionCard)]
        return cards[0] if cards else None

    def menu(self) -> list[str]:
        """What stands under the mark in the menu bar when somebody opens it."""

        assert self.life.windows.menu is not None
        menu = self.life.windows.menu.menu
        menu.aboutToShow.emit()
        rows = [row.text() for row in menu.actions() if row.isVisible() and row.text()]
        menu.aboutToHide.emit()
        return rows

    def words(self, window: QWidget | None = None) -> str:
        """All that can be read in a window, the main one if nobody says which."""

        pump()
        return " / ".join(one.words for one in read(window or self.window))

    def reads(self, words: str, window: QWidget | None = None) -> None:
        """Wait until this can be read there."""

        end = 200
        while words not in (seen := self.words(window)):
            end -= 1
            assert end, f"{words!r} is not in: {seen}"
            passes(0.05)


__all__ = ["App"]

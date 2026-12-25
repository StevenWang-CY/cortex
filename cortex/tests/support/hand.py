"""The real program, and somebody at it who does what is written to its input, one line at a time.

    python -m cortex.tests.support.hand <mistakes to plant>

A line is a list of words, such as ``["menu", "Quit Cortex"]``. What came of it is written to the
output, after everything that follows from it in the windows has happened. ``PLANTED`` has the
mistakes: each is one that a part of the program could have, and is there before the program is.
What only some of this needs is loaded where it is used, or the program would find it there.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from typing import Any, NoReturn

from PySide6.QtCore import QObject, QSocketNotifier, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from cortex.apps.desktop_shell.app import life as module
from cortex.apps.desktop_shell.app import windows
from cortex.apps.desktop_shell.app.life import Life
from cortex.apps.desktop_shell.views.menubar.menu import MenuBar

# -- what somebody does -------------------------------------------------------


class Hand(QObject):
    def __init__(self, life: Life) -> None:
        super().__init__(life)
        self.life = life
        self._unread = b""
        self._heard = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Type.Read, self)
        self._heard.activated.connect(self._read)

    def _read(self) -> None:
        said = os.read(sys.stdin.fileno(), 65536)
        if not said:
            self._heard.setEnabled(False)
        *lines, self._unread = (self._unread + said).split(b"\n")
        for line in lines:
            what, *about = json.loads(line)
            try:
                answer = {"done": getattr(self, what)(*about)}
            except Exception as error:
                answer = {"error": f"{type(error).__name__}: {error}"}
            print(json.dumps(answer), flush=True)

    def words(self) -> list[str]:
        """What can be read in the windows that are open."""

        from cortex.tests.support.reading import read

        shown = [window for window in self.life.windows.built if window.isVisible()]
        return [one.words for window in shown for one in read(window)]

    def menu(self, press: str = "") -> list[str]:
        """Open the menu under the mark, and press a row of it."""

        assert self.life.windows.menu is not None
        menu = self.life.windows.menu.menu
        menu.aboutToShow.emit()
        rows = {row.text(): row for row in menu.actions() if row.isVisible() and row.text()}
        menu.aboutToHide.emit()
        if press:
            rows[press].trigger()
        return list(rows)

    def types(self, goal: str) -> None:
        """A goal into the first line of Today, and nothing after it: no Return."""

        window = self.life.windows.main
        window.activateWindow()
        window.today.goal.headline.click()
        assert window.today.goal.field is not None
        QTest.keyClicks(window.today.goal.field.line, goal)

    def returns(self) -> None:
        field = self.life.windows.main.today.goal.field
        assert field is not None
        QTest.keyClick(field.line, Qt.Key.Key_Return)

    def goes(self, place: Any) -> None:
        self.life.windows.main.show_place(place)

    def moves(self, x: str, y: str) -> list[int]:
        window = self.life.windows.main
        window.move(int(x), int(y))
        return [window.pos().x(), window.pos().y()]

    def stands(self) -> list[int]:
        """Where the window is."""

        at = self.life.windows.main.pos()
        return [at.x(), at.y()]

    def closes(self) -> None:
        """Every window there is."""

        for window in self.life.windows.built:
            window.close()

    def comes_back(self) -> None:
        """Somebody presses the mark in the Dock, or opens the app once more."""

        self.life.comes_back()

    def quits(self) -> None:
        """What Qt does for its own "Quit", and whoever calls it."""

        QApplication.quit()


# -- what can go wrong ----------------------------------------------------------


def _broken(*_: object, **__: object) -> NoReturn:
    raise RuntimeError("planted")


def _hangs(*_: object, **__: object) -> NoReturn:
    time.sleep(100)
    raise AssertionError


def _no_window() -> None:
    windows.main_window = _broken


def _no_card() -> None:
    from cortex.apps.desktop_shell.views.suggestion import card

    card.SuggestionCard = _broken  # type: ignore[misc]


def _no_page() -> None:
    from cortex.apps.desktop_shell.app import settings

    settings.PrivacyPage = _broken  # type: ignore[assignment, misc]


def _deaf_menu() -> None:
    MenuBar.apply_day = MenuBar.apply_away = _broken  # type: ignore[method-assign]


def _card_that_stays() -> None:
    _on_the_way_out(_broken)


def _card_that_hangs() -> None:
    _on_the_way_out(_hangs)


def _on_the_way_out(forget: Callable[..., NoReturn]) -> None:
    """There is a card, and from the moment somebody quits it does this when it is to go."""

    from cortex.apps.desktop_shell.views.suggestion.card import SuggestionCard

    quits = Life.quit

    def quit_it(self: Life) -> None:
        if not self._leaving:
            assert self.windows.card is not None
            SuggestionCard.forget = forget  # type: ignore[method-assign]
        quits(self)

    Life.quit = quit_it  # type: ignore[method-assign]


def _start_that_hangs() -> None:
    from cortex.services.runtime_daemon import CortexDaemon

    async def take_up(self: CortexDaemon) -> None:
        import asyncio

        await asyncio.Event().wait()

    CortexDaemon.take_up = take_up  # type: ignore[method-assign]


def _start_that_stands_still() -> None:
    from cortex.services.runtime_daemon import CortexDaemon

    async def take_up(self: CortexDaemon) -> None:
        _hangs()

    CortexDaemon.take_up = take_up  # type: ignore[method-assign]


def _end_that_stands_still() -> None:
    from cortex.services.runtime_daemon import CortexDaemon

    async def end(self: CortexDaemon) -> None:
        _hangs()

    CortexDaemon._end = end  # type: ignore[method-assign]


def _little_time() -> None:
    """Nobody wants to wait eighteen seconds in a test. How many there are really is looked at in
    ``test_the_times.py``."""

    module.WITHIN = 4.0  # type: ignore[misc]


def _names_nobody() -> None:
    """No mistake: so macOS answers when somebody asks which program of another account listens."""

    from cortex.libs.utils.daemon_process import DaemonProcess

    DaemonProcess.is_ours = lambda self, port: False  # type: ignore[method-assign]


def _starts_something() -> None:
    """No mistake either: something that the program has started, and that would go on without it."""

    subprocess.Popen(["/bin/sleep", "600"])


def _says_what_is_loaded() -> None:
    """No mistake, but a look: which modules there are once the first picture is drawn."""

    start = Life.start

    def say_and_start(self: Life) -> None:
        print(json.dumps({"done": list(sys.modules)}), flush=True)
        start(self)

    Life.start = say_and_start  # type: ignore[method-assign]


def _signals_only_ours() -> None:
    """No mistake either: see ``only_ours.py``. It is asked for where another Cortex is to quit,
    because to load it is something that the program itself does not do so early."""

    from cortex.tests.support import only_ours

    only_ours.begins(only_ours.of_this_group())


PLANTED: Mapping[str, Callable[[], None]] = {
    "the window cannot be built": _no_window,
    "the card cannot be built": _no_card,
    "a page cannot be built": _no_page,
    "the menu fails at every letter": _deaf_menu,
    "the card fails as it goes": _card_that_stays,
    "the card hangs as it goes": _card_that_hangs,
    "the start waits for ever": _start_that_hangs,
    "the start stands still": _start_that_stands_still,
    "the end stands still": _end_that_stands_still,
    "four seconds are enough": _little_time,
    "it says what is loaded": _says_what_is_loaded,
    "it has started something": _starts_something,
    "macOS names nobody who listens": _names_nobody,
    "it ends nobody but whom the test has started": _signals_only_ours,
}


def _with_a_hand() -> None:
    begins = Life.begins
    hands: list[Hand] = []

    def begin(self: Life, *, at_login: bool = False) -> None:
        begins(self, at_login=at_login)
        if not hands:
            hands.append(Hand(self))

    Life.begins = begin  # type: ignore[method-assign]


def main() -> int:
    from cortex.apps.desktop_shell.bootstrap import run_guarded
    from cortex.apps.desktop_shell.main import main as program

    planted, sys.argv = sys.argv[1:], sys.argv[:1]
    for name in planted:
        PLANTED[name]()
    _with_a_hand()
    return run_guarded(program)


if __name__ == "__main__":
    sys.exit(main())

"""All windows of the app with a daemon that is played, and a hand that presses whatever there is.

Each thing to press is known by its name, or by the names on the way to it: "Pause / 15 min". What
comes of a press is told in a few words: what Cortex heard, what the Mac was asked for, or where
somebody is then.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import SIGNAL, QMetaMethod, QObject, Qt, Signal
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QLineEdit, QMenu, QWidget
from shiboken6 import isValid

from cortex.apps.desktop_shell.app import at_login, elsewhere, over_http
from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.pages import Shared
from cortex.apps.desktop_shell.app.presenter import Presenter
from cortex.apps.desktop_shell.app.windows import Windows
from cortex.apps.desktop_shell.ui.day_line import Stretch
from cortex.apps.desktop_shell.ui.pressable import Pressable
from cortex.apps.desktop_shell.views.breathing.sound import BreathSound
from cortex.apps.desktop_shell.views.now import Trouble
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.this_mac import Installed
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup import progress
from cortex.apps.desktop_shell.views.setup.progress import STOPS
from cortex.libs.config.settings import CortexConfig
from cortex.scripts.desktop_scenes import documents
from cortex.scripts.desktop_scenes.programs import NOT_THERE, AtOnce, OneMac
from cortex.services.keeping import local_time
from cortex.tests.support.desktop import application, parts, pump, spoken
from cortex.tests.support.reading import read
from cortex.tests.unit.desktop.drawer import FROM_ANTHROPIC, Drawer
from cortex.tests.unit.desktop.played_engine import PlayedEngine

NOW = documents("day")["two Macs"]["table"]["now"]
View = QWidget | QMenu
Make = Callable[[], tuple["Hand", View]]
"""Opens a view anew, as somebody finds it."""
_WRITES = {
    "What are you working on?": "Fix the parser", "Key": FROM_ANTHROPIC, "Name of this Mac": "Desk",
    "Relay": "relay.example.org", "Door key": "correct horse battery",
    "Code": "relay.example.org/K7QM-2XPD-9RTW-4HNB",
}
IN_VAIN = "nothing"
_BY_ITSELF = frozenset({"PAGE_WATCH", "STATE_WATCH"})
"""What a page says because it is seen."""


class Hand:
    """``first``: nobody has been through the first day."""

    def __init__(self, patch: pytest.MonkeyPatch, folder: Path, *, first: bool = False, **keys: Any) -> None:
        application()
        self.heard: list[str] = []
        self._listen(patch, folder, first=first)
        self.engine = PlayedEngine()
        self.cortex, errands = Presenter(self.engine), AtOnce()  # type: ignore[arg-type]
        self.keys, self.kept = Drawer(*keys.get("keys", ())), dict[str, str]()
        self.mac = _ThisMac(self._note)
        self.windows = Windows(Shared(
            cortex=self.cortex, config=CortexConfig(), store=Store({}, self.cortex.change),
            programs=Programs(self.mac, lambda text: self._note(f"copies {Path(text).name}"), errands=errands),
            keys=self.keys, errands=errands, kept=self.kept,  # type: ignore[arg-type]
            remedy=lambda name: self._note(f"remedy {name}"), clock=lambda: NOW,
        ))  # fmt: skip

    def _note(self, what: str) -> None:
        self.heard.append(what)

    def _listen(self, patch: pytest.MonkeyPatch, folder: Path, *, first: bool) -> None:
        """Whatever leaves the app is written down here, and goes nowhere."""

        note, over = self._note, folder / "over"
        over.unlink(missing_ok=True)
        (folder / "first day.json").unlink(missing_ok=True)
        if not first:
            over.write_text("completed 2\n")
        # The hours of the week are called as they are written here, on every Mac.
        patch.setattr(local_time, "_hours24", lambda: True)
        patch.setattr(BreathSound, "play_from", lambda *_: note("a breath to be heard"))
        patch.setattr(BreathSound, "stop", lambda _: None)
        patch.setattr(progress, "finished_path", lambda: over)
        patch.setattr(progress, "progress_path", lambda: folder / "first day.json")
        for name in ("show_page", "show_camera_access", "show_the_clock", "show_log", "show_licences"):
            patch.setattr(elsewhere, name, lambda *what, name=name: note(" ".join((name, *what))))
        patch.setattr(QDesktopServices, "openUrl", lambda url: note(f"openUrl {url.toString()}"))
        patch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(folder / "a file"), ""))
        patch.setattr(at_login, "now", lambda: "off")
        patch.setattr(at_login, "wish", lambda on: (note(f"at login: {on}"), ("on" if on else "off", ""))[1])
        patch.setattr(at_login, "show_the_list", lambda: note("the list of what opens at login"))
        for name in (
            "save_copy", "erase_everything", "erase_a_day", "make_another_key", "press_about_macs",
        ):  # fmt: skip
            patch.setattr(over_http, name, self._over_http(name))

    def _over_http(self, name: str) -> Callable[..., Any]:
        def ask(_: CortexConfig, *what: object, **named: object) -> Any:
            said = [_plain(one) for one in what]
            self._note(" ".join((name, *said, *(f"{key}={value}" for key, value in named.items()))))
            return ()

        return ask

    # -- what Cortex says --------------------------------------------------

    def tells(self, about: str, kind: str, state: str, **change: Any) -> None:
        self.engine.tells(about, {**documents(kind)[state], **change})
        pump()

    def answers(self, about: str, said: dict[str, Any], *, to: str = "") -> None:
        """To everybody who has asked, or only to those who have asked for this."""

        asked = [*zip(self.engine.said, self.engine.names, strict=True)]
        for question in [name for (what, _), (name, _) in asked if name and to in ("", what)]:
            self.engine.tells(about, said, question)
        pump()

    def stands(self, running: Any, trouble: Trouble | None = None) -> None:
        self.engine.standing = Standing(running, trouble)
        self.engine.stands.emit(self.engine.standing)
        pump()

    # -- what there is to press --------------------------------------------

    def there(self, view: View) -> dict[str, Callable[[], None]]:
        """How each thing is pressed, by its name. Of two with one name the second has it twice."""

        found: dict[str, Callable[[], None]] = {}

        def add(name: str, press: Callable[[], None]) -> None:
            # The name of a day tells all of it.
            name = name.split(". ")[0]
            found[f"{name}, again" if name in found else name] = press

        if isinstance(view, QMenu):
            view.aboutToShow.emit()
            for row in _rows(view):
                add(" / ".join(row[0]), row[1].trigger)
            return found
        for part in parts(view):
            if isinstance(part, QLineEdit) and part.isEnabled():
                add(f"{spoken(part)} (written)", lambda line=part: _write(line))
            elif isinstance(part, Stretch):
                # One stands for all of which the same can be said.
                can_be_said = " or ".join(word.label for word in part.part.words)
                found.setdefault(f"a stretch ({can_be_said})", part.click)
            elif isinstance(part, Pressable) and part.isEnabled():
                add(spoken(part), part.click)
        return found

    def is_at(self) -> str:
        """Which windows can be seen, which of them has the keyboard, and where in the main one
        somebody is."""

        seen = [
            f"{type(one).__name__}{'*' if one.isActiveWindow() else ''}"
            for one in self.windows.built if one.isVisible()
        ]
        first, main = self.windows.first_day, self.windows._main
        if first is not None:
            seen.append(STOPS[first.here][1])
        if main is not None and main.isVisible():
            seen += [main.place, main.settings.here if main.place == "settings" else main.days.day.opened]
        return " ".join(one for one in seen if one)

    def said(self) -> list[str]:
        """What was heard since this was asked for the last time."""

        letters = [_in_words(about, letter) for about, letter in self.engine.said if about not in _BY_ITSELF]
        self.engine.said.clear()
        clipboard = QGuiApplication.clipboard()
        if copied := clipboard.text():
            self._note(f"copies {copied.splitlines()[0]}")
            clipboard.clear()
        kept = [f"keeps {name} {value}" for name, value in self.kept.items() if name not in _WHERE]
        heard, self.heard[:] = [*letters, *kept, *self.heard], []
        for name in [name for name in self.kept if name not in _WHERE]:
            del self.kept[name]
        return heard

    def goes(self) -> None:
        for window in self.windows.built:
            window.hide()
            window.deleteLater()
        if self.windows.menu is not None:
            self.windows.menu.deleteLater()
        pump()


class _ThisMac(OneMac):
    """It has a browser and an editor, and notes what is done to them."""

    def __init__(self, note: Callable[[str], None]) -> None:
        super().__init__({"chrome": NOT_THERE, "vscode": NOT_THERE})
        self._note = note

    def connect(self, one: Installed) -> Path | None:
        self._note(f"connects {one.program.name}")
        return super().connect(one)

    def open_page(self, one: Installed) -> bool:
        self._note(f"opens the extensions of {one.program.name}")
        return super().open_page(one)


_WHERE = frozenset({"window", "drawn", "first suggestion"})
"""What the windows remember of themselves."""


def everything(make: Make, *, but: Collection[str] = (), deep: int = 2) -> dict[str, str]:
    """Press all there is ``but`` these, each in a view of its own, and tell what came of it. What a
    press brings up, such as the answers to a question, is pressed as well, up to so many presses
    ``deep``."""

    found: dict[str, str] = {}
    hand, view = make()
    at_first = list(hand.there(view))
    hand.goes()
    ways: list[tuple[str, ...]] = [(name,) for name in at_first if name not in but]
    while ways:
        way = ways.pop(0)
        hand, view = make()
        for name in way[:-1]:
            hand.there(view)[name]()
            pump()
        press, where, words = hand.there(view)[way[-1]], hand.is_at(), _words(view)
        hand.said()
        press()
        pump()
        now = [] if isinstance(view, QMenu) or not isValid(view) else list(hand.there(view))
        came = [name for name in now if name not in at_first and name not in way]
        heard, there = hand.said(), hand.is_at()
        if heard or there != where:
            what = "; ".join([f"goes to {there or 'nowhere'}"] * (there != where) + heard)
        elif came and len(way) < deep:
            what = "asks"
            ways += [(*way, name) for name in came]
        elif len(way) > 1 and now == at_first:
            what = "as before"
        else:
            what = "is shown" if not isValid(view) or _words(view) != words else IN_VAIN
        found[" / ".join(way)] = what
        hand.goes()
    return found


def _rows(menu: QMenu, above: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], QAction]]:
    found = []
    for row in menu.actions():
        if not row.isVisible() or not row.isEnabled() or not row.text():
            continue
        below, name = row.menu(), (*above, row.text())
        found += _rows(below, name) if isinstance(below, QMenu) else [(name, row)]
    return found


def _write(line: QLineEdit) -> None:
    line.setText(_WRITES.get(spoken(line), "something"))
    QTest.keyClick(line, Qt.Key.Key_Return)


def _words(view: View) -> list[str]:
    return [] if isinstance(view, QMenu) else [one.words for one in read(view)]


def _in_words(about: str, letter: dict[str, Any]) -> str:
    return " ".join((about, _plain(letter))).strip()


def _plain(what: object) -> str:
    """Without what says nothing about a press: numbers of questions, and whatever is not set."""

    if isinstance(what, str) and what.startswith("/"):
        return Path(what).name
    if not isinstance(what, dict):
        return str(what)
    if what and all(isinstance(value, bool) for value in what.values()):
        return "+".join(name for name, on in what.items() if on)
    if what.keys() == {"change"}:
        return " ".join(f"{name}={_plain(value)}" for name, value in what["change"].items())
    return " ".join(
        f"{name}={_plain(value)}" for name, value in what.items()
        if value not in (None, "", False, [], ()) and name not in ("request_id", "manifest_sha256")
    )


def listeners(part: QObject) -> dict[str, int]:
    """How many there are for each signal that a class of Cortex has given it."""

    meta, found = part.metaObject(), {}
    ours = {
        name for one in type(part).__mro__ if one.__module__.startswith("cortex.")
        for name, value in vars(one).items() if isinstance(value, Signal)
    }
    for index in range(meta.methodCount()):
        method = meta.method(index)
        name = bytes(method.name().data()).decode()
        if name in ours and method.methodType() is QMetaMethod.MethodType.Signal:
            found[name] = part.receivers(SIGNAL(bytes(method.methodSignature().data()).decode()))
    return found


__all__ = ["IN_VAIN", "NOW", "Hand", "Make", "View", "everything", "listeners"]

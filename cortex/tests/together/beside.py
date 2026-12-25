"""The browser and the editor. They are programs of Node, built from ``tests/together`` of the
browser's extension, and each question to them is a line of JSON, as is its answer."""

from __future__ import annotations

import json
import os
import pwd
import subprocess
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any, NamedTuple

from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT
from cortex.tests.support.desktop import until

APPS = Path(__file__).resolve().parents[2] / "apps"
BROWSER, EDITOR = APPS / "browser_extension/build", APPS / "vscode_extension/out"
_PROGRAMS = BROWSER / "together"
_BUILT = (BROWSER / "test/build.json", _PROGRAMS / "surfaces.mjs", EDITOR / "panel/panel.js")
# Playwright has put its browser there, and would look for it in the home that is made up here.
_CHROMIUM = Path(pwd.getpwuid(os.getuid()).pw_dir, "Library/Caches/ms-playwright")


def missing() -> list[str]:
    """What has to be built before."""

    return [str(file.relative_to(APPS)) for file in _BUILT if not file.exists()]


def port() -> int:
    """Where this build of the extension looks for Cortex over HTTP. The line is one further."""

    found = int(json.loads(_BUILT[0].read_text())["port"])
    assert not {found, found + 1} & {HTTP_API_PORT, WEBSOCKET_PORT}, "somebody's own Cortex is there"
    return found


class Page(NamedTuple):
    """What somebody can read on one. ``cortex/apps/browser_extension/tests/together/look.ts``."""

    words: tuple[str, ...]
    buttons: tuple[str, ...]
    line: str
    """The day, as it is read out."""
    marker_is_parted: bool
    mark_is_parted: bool

    @property
    def text(self) -> str:
        return " ".join(self.words)


class Beside:
    """``home`` has the key of Cortex, and ``work`` is the folder that is open in the editor. What the
    extension there wants to keep goes to ``keeps``."""

    def __init__(self, home: Path, work: Path, keeps: Path, ahead_ms: int) -> None:
        about = {
            "program": str(_PROGRAMS / "window.mjs"), "panel": str(EDITOR / "panel"),
            "home": str(home), "keeps": str(keeps), "work": str(work),
            "port": port() + 1, "ahead": ahead_ms,
        }  # fmt: skip
        self._process = subprocess.Popen(
            ["node", str(_PROGRAMS / "surfaces.mjs"), json.dumps(about)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env={"PLAYWRIGHT_BROWSERS_PATH": str(_CHROMIUM), **os.environ, "HOME": str(home)},
        )  # fmt: skip
        self.wanted: list[str] = []
        """What the browser has asked of the native host: to ``start`` Cortex, or to ``stop`` it."""
        self._asked = 0
        self._said: dict[int, Mapping[str, Any]] = {}
        self._is_up = False
        threading.Thread(target=self._listen, daemon=True).start()
        until(lambda: self._is_up or self._has_ended, 90)
        assert self._is_up, "the browser and the editor did not begin"

    # -- what somebody does there ---------------------------------------------

    def tells_the_time(self, ahead_ms: int) -> None:
        self._does("time", ahead=ahead_ms)

    def opens(self, name: str, address: str) -> None:
        """A tab, which has this name from then on."""

        self._does("tab", on=name, address=address)

    def new_tab(self, name: str) -> None:
        self._does("newtab", on=name)

    def popup(self) -> None:
        self._does("popup")

    def goes_to(self, name: str) -> None:
        self._does("front", on=name)

    def closes(self, name: str) -> None:
        self._does("close", on=name)

    def presses(self, name: str, *buttons: str) -> None:
        """One after the other, each once it is there."""

        for words in buttons:
            self._does("press", on=name, words=words)

    def writes(self, name: str, text: str) -> None:
        """Where the cursor is, and Return."""

        self._does("write", on=name, text=text)

    def in_the_editor(self, does: str, **about: Any) -> None:
        """``cortex/apps/vscode_extension/test/together/orders.ts`` says what there is to do."""

        self._does("editor", order={"does": does, **about})

    # -- what somebody sees there -----------------------------------------------

    def page(self, name: str) -> Page:
        seen = self._does("look", on=name)
        parted = seen["parted"]
        return Page(
            tuple(seen["words"]), tuple(seen["buttons"]), seen["line"], parted["marker"], parted["mark"]
        )

    def page_when(self, name: str, is_so: Callable[[Page], bool]) -> Page:
        """That page, once this is so. It draws what it has heard a moment later, and on a busy Mac that
        moment is longer than the way of a test from a press to a look."""

        seen: list[Page] = []

        def looks() -> bool:
            seen[:] = [self.page(name)]
            return is_so(seen[0])

        try:
            until(looks, 10)
        except AssertionError:
            raise AssertionError(f"{name} only says: {' / '.join(seen[0].words)}") from None
        return seen[0]

    def browser(self) -> dict[str, Any]:
        """Its ``tabs``, what the ``mark`` in the toolbar is called, and which day (``rev``) the
        extension knows."""

        return dict(self._does("browser"))

    def editor(self) -> dict[str, Any]:
        """The status ``bar``, every message ``box``, and the ``log`` of the extension."""

        return dict(self._does("editor", order={"does": "look"}))

    def complaints(self) -> list[str]:
        """Of the pages, of the worker and of the panel."""

        return list(self._does("complaints"))

    # -- the end -------------------------------------------------------------------

    def ends(self) -> None:
        with suppress(AssertionError):
            self._does("quit")
        try:
            self._process.wait(10)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()

    # -- inside ----------------------------------------------------------------------

    @property
    def _has_ended(self) -> bool:
        return self._process.poll() is not None

    def _listen(self) -> None:
        assert self._process.stdout is not None
        for line in self._process.stdout:
            said = json.loads(line)
            if "up" in said:
                self._is_up = True
            elif "wants" in said:
                self.wanted.append(said["wants"])
            else:
                self._said[said["id"]] = said

    def _does(self, what: str, **about: Any) -> Any:
        """The windows of the app live meanwhile."""

        assert self._process.stdin is not None and not self._has_ended, "they have ended"
        self._asked += 1
        number = self._asked
        self._process.stdin.write(json.dumps({"id": number, "do": what, **about}) + "\n")
        self._process.stdin.flush()
        until(lambda: number in self._said or self._has_ended, 60)
        said = self._said.pop(number, {"failed": "they have ended"})
        assert "failed" not in said, f"{what} {about}: {said['failed']}"
        return said["done"]


__all__ = ["Beside", "Page", "missing", "port"]

"""The program itself, drawn by macOS as on somebody's desk, and nothing of it is ever seen.

It is a process of its own that macOS allows neither a mark in the Dock nor a window, and
whatever would show one only says so. The daemon in it is played: it takes as long as it is
told. What happens is printed, one word to a line.

    python -m cortex.tests.support.unseen <how it is to end> <seconds the daemon needs for that>
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
from typing import Any

from PySide6.QtCore import QTimer

from cortex.apps.desktop_shell.app import engine, life, windows


def say(*words: object) -> None:
    print(*words, flush=True)


class Daemon:
    def __init__(self, needs: float) -> None:
        self.begun, self.over, self.needs = asyncio.Event(), asyncio.Event(), needs

    async def run(self) -> None:
        self.begun.set()
        await self.over.wait()
        say("ended")

    async def stop(self) -> None:
        say("stops")
        await asyncio.sleep(self.needs)
        self.over.set()

    async def join(self, name: str, hear: object) -> Daemon:
        say("joined")
        return self

    async def say(self, *_: object, **__: object) -> None: ...


def main(how: str, needs: float) -> int:
    from AppKit import NSApplication, NSApplicationActivationPolicyProhibited

    mac = NSApplication.sharedApplication()
    mac.setActivationPolicy_(NSApplicationActivationPolicyProhibited)

    def end() -> None:
        if how == "terminal":
            os.kill(os.getpid(), signal.SIGTERM)
        elif how == "by itself":
            QTimer.singleShot(300, lambda: os.kill(os.getpid(), signal.SIGTERM))
            program.engine._turn._loop.call_soon_threadsafe(made[0].over.set)  # type: ignore[union-attr]
        else:
            if how == "the dock first":
                # It asks whoever is there, and that is Qt by now.
                mac.delegate().applicationShouldHandleReopen_hasVisibleWindows_(mac, False)
            for _ in range(2 if how == "macos, twice" else 1):
                mac.terminate_(None)

    made: list[Daemon] = []

    def make() -> Any:
        made.append(Daemon(needs))
        return made[-1]

    engine._the_daemon = make  # type: ignore[assignment]
    windows.MenuBar.show = lambda _: say("the mark")  # type: ignore[method-assign]
    windows.Windows.show_first_day = lambda _: False  # type: ignore[method-assign]
    windows.Windows.show = lambda _, page="": say("a window")  # type: ignore[method-assign]
    if how == "hangs":
        life.WITHIN = 0.5  # type: ignore[misc]
    program: Any = None
    begins = life.Life.begins

    def begin(self: life.Life, *, at_login: bool = False) -> None:
        nonlocal program
        if program is None:
            program = self
            say("begins, at login" if at_login else "begins")
            QTimer.singleShot(400, self, end)
        begins(self, at_login=at_login)

    life.Life.begins = begin  # type: ignore[method-assign]
    code = life.run()
    say("comes back")
    return code


if __name__ == "__main__":
    os.environ["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"
    os.environ.pop("QT_QPA_PLATFORM", None)
    sys.exit(main(sys.argv[1], float(sys.argv[2])))

"""The Mac of one person, with everything of Cortex on it."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Coroutine, Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QTimer

from cortex.apps.desktop_shell.app import elsewhere
from cortex.apps.desktop_shell.views.claude.keychain import Kept
from cortex.libs.config.settings import CortexConfig, StorageConfig
from cortex.libs.llm.providers import Provider
from cortex.libs.schemas.views import DayView, SuggestionView
from cortex.libs.utils import secrets
from cortex.services import runtime_daemon
from cortex.services.runtime_daemon import CortexDaemon
from cortex.tests.support.app import App
from cortex.tests.support.claude import NoKeychain, Server, stand_in
from cortex.tests.support.desktop import pump, until
from cortex.tests.support.eyes import PlayedEyes
from cortex.tests.support.played import CODE, PlayedMac, the_computer
from cortex.tests.together.beside import Beside, port
from cortex.tests.together.clock import Loop, Running
from cortex.tests.unit.desktop.drawer import Drawer

MINUTE = 60.0
AT_ONCE = 5 * MINUTE
"""So much passes before the browser and the editor are told what time it is."""
NOWHERE = "http://127.0.0.1:9"
FILES = {"src/parser.py": 200, "src/lexer.py": 80, "README.md": 60}
_SOURCE = (
    "def parse_row(row):", "    str = row[0]", "    name = str.strip()", "    if not name:",
    "        return None", "    log(name)", "    return str(count)",
)  # fmt: skip


class _OneDrawer(Drawer):
    """The window keeps the key of Claude there, and the daemon reads it."""

    def __init__(self, daemons: NoKeychain) -> None:
        super().__init__()
        self._daemons = daemons

    def keep(self, provider: Provider, key: str) -> Kept:
        self._daemons.keep(provider.id, key)
        return super().keep(provider, key)


class Whole:
    """``app`` is the app of this process, and ``beside`` are the browser and the editor, once they
    have come. ``mac`` says what macOS would, and ``claude`` answers in place of Anthropic. Without it
    nobody can be asked."""

    def __init__(
        self, folder: Path, patch: pytest.MonkeyPatch, begins: datetime, *, first: bool = False,
        claude: Server | None = None,
    ) -> None:  # fmt: skip
        self.folder, self.clock = folder, Running(begins)
        self.work = folder / "work"
        for name, lines in FILES.items():
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            text = "".join(f"{_SOURCE[line % len(_SOURCE)]}\n" for line in range(1, lines + 1))
            (self.work / name).write_text(text)
        self.mac, self.eyes = PlayedMac(self.clock), PlayedEyes()
        self.mac.front = CODE
        self._loop: Loop | None = None
        self._beside: Beside | None = None
        patch.setattr(asyncio, "new_event_loop", lambda: Loop(self.clock))
        self._patch, self._drawer = patch, _OneDrawer(NoKeychain(patch))
        for name in ("keep", "forget"):
            patch.setattr(secrets, name, _nobody_writes_there)
        stand_in(patch, NOWHERE if claude is None else claude.address)
        self.shown: list[str] = []
        """What Cortex would have opened outside its own windows. On this Mac nothing opens."""
        opens = SimpleNamespace(openUrl=lambda url: self.shown.append(url.toString()))
        patch.setattr(elsewhere, "QDesktopServices", opens)
        # Whoever wants Cortex to end from outside has its process ended. Here that is the one of the test.
        ends = SimpleNamespace(getpid=os.getpid, kill=lambda *_: self._quits())
        patch.setattr(runtime_daemon, "os", ends)
        self.app = self._opens(first=first)

    def _quits(self) -> None:
        """Called in the daemon's thread."""

        QTimer.singleShot(0, self.app.life, self.app.life.quit)

    def _opens(self, *, first: bool = False) -> App:
        app = App(
            self.folder, self._patch, first=first, clock=self.clock, make=self._daemon,
            keys=self._drawer,
        )  # fmt: skip
        for api in (app.api, app.config.api):
            api.port, api.ws_port = port(), port() + 1
        return app.begins()

    def _daemon(self, app: App) -> CortexDaemon:
        """Called in the daemon's thread."""

        app.loop = loop = asyncio.get_running_loop()
        assert isinstance(loop, Loop)
        self._loop = loop
        self.daemon = CortexDaemon(
            CortexConfig(storage=StorageConfig(path=str(self.folder / "data")), api=app.api),
            clock=self.clock, mac=self.mac, camera=lambda *_: self.eyes,
        )  # fmt: skip
        self.daemon.parts.link._computer = the_computer
        return self.daemon

    # -- beginning and end ----------------------------------------------------------

    def everybody_comes(self) -> None:
        """The browser and the editor are opened, and find Cortex."""

        home, keeps = Path(os.environ["HOME"]), self.folder / "editor"
        self._beside = Beside(home, self.work, keeps, self.clock.ahead_ms())
        self._waits_for_everybody()

    def is_opened_again(self) -> None:
        """Somebody has ended the app, and opens it. The others find it by themselves."""

        assert self.app.is_over
        self.clock.restart()
        self.app = self._opens()
        for _ in range(12):
            self.passes(1 / 12)
            if self._everybody_is_there():
                return
        self._waits_for_everybody()

    def _everybody_is_there(self) -> bool:
        there = {line.kind for line in self.daemon.server.connected()}
        return there >= {"desktop", "chrome", "vscode"}

    def _waits_for_everybody(self) -> None:
        until(self._everybody_is_there)

    @property
    def beside(self) -> Beside:
        assert self._beside is not None, "the browser and the editor are not open yet"
        return self._beside

    def ends(self) -> None:
        if self._beside is not None:
            self._beside.ends()
        if not self.app.is_over:
            self.app.goes()

    # -- what everybody was told last ------------------------------------------------

    @property
    def day(self) -> DayView:
        day = self.app.life._cortex.day.last
        assert day is not None
        return day

    @property
    def suggestion(self) -> SuggestionView | None:
        """Nothing, once it is gone."""

        view = self.app.life._cortex.suggestion.last
        return None if view is None or view.phase == "gone" else view

    @property
    def now(self) -> str:
        """'9:26'."""

        at = datetime.fromtimestamp(self.clock.unix_ms() / 1000)
        return f"{at.hour}:{at.minute:02}"

    # -- time -------------------------------------------------------------------------

    def hands(self, seconds: Iterator[float] = iter(())) -> None:
        """From now on somebody touches the Mac at these seconds, or never."""

        self.mac.is_used_at(seconds)

    def passes(self, minutes: float) -> None:
        """Whatever is due happens when it is due, and nobody waits for it."""

        left = minutes * MINUTE
        while left > 0:
            step = min(left, AT_ONCE)
            self.there(self._passes(step))
            left -= step
            self._timers_of_the_windows()
            if self._beside is not None:
                self._beside.tells_the_time(self.clock.ahead_ms())

    def comes_to_rest(self) -> None:
        """Whatever was on its way has arrived, and everybody knows what time it is."""

        self.there(self._calm())
        self.beside.tells_the_time(self.clock.ahead_ms())
        self.there(self._calm())
        pump()

    def there(self, work: Coroutine[Any, Any, None]) -> None:
        """In the thread of the daemon. The windows live meanwhile."""

        assert self._loop is not None
        done = asyncio.run_coroutine_threadsafe(work, self._loop)
        until(done.done, 90)
        done.result()

    # -- inside --------------------------------------------------------------------------

    async def _passes(self, seconds: float) -> None:
        loop = self._loop
        assert loop is not None
        end = loop.time() + seconds
        while loop.time() < end:
            await self._calm()
            if (step := min(loop.next_timer(), end) - loop.time()) > 0:
                self.clock.jump(step)
            await asyncio.sleep(0)
        await self._calm()

    async def _calm(self) -> None:
        """Nobody is at work, nothing is on its way to anybody, and nobody owes an answer. What is asked
        of a person waits for them."""

        assert self._loop is not None
        server, asked = self.daemon.server, self.daemon.parts.claude
        end, calm = time.monotonic() + 20, 0
        while calm < 4:
            assert time.monotonic() < end, "it does not come to rest"
            is_busy = (
                self._loop.at_work > 0
                or any(line._waiting for line in server._lines)
                or any(
                    question.what != "BREATHING_SCREEN"
                    for line in server._lines for question in line._questions.values()
                )
                or any(getattr(socket, "pending_pings", None) for socket in server._sockets.values())
                or bool(getattr(asked._planner, "_on_the_way", None))
            )  # fmt: skip
            calm = 0 if is_busy else calm + 1
            await asyncio.sleep(0.0005 if is_busy else 0)

    def _timers_of_the_windows(self) -> None:
        """Those of Qt go by the real clock. What they would have done by now is done here."""

        windows = self.app.life.windows
        if (card := self.app.card) is not None and card._next_look.isActive():
            card._come_or_go()
        if windows._main is not None and windows._main.today._minute.isActive():
            windows._main.today._draw()
        pump()


def _nobody_writes_there(*_: Any, **__: Any) -> None:
    raise AssertionError("nobody writes to a Keychain here")


__all__ = ["MINUTE", "Whole"]

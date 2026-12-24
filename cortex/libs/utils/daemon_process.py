"""The daemon, seen by whoever is not the daemon: finding it, asking it something, stopping it.

The native host of the browser and ``run_dev`` do so. To stop somebody else's process is the
most dangerous thing they do, so nobody is touched who is not surely the daemon. It is found
in three ways: it writes its number into ``daemon.pid``, it listens on two ports of this Mac,
and it is started with one of a few command lines. Whoever is *connected* to those ports is a
client, a browser for instance, and nobody asks for them. Whatever is found has to have the
command line of a daemon as well, because a number may have been given to somebody else since,
and a port may have been taken by another program.

It needs nothing but Python itself, because a browser starts the native host anew for every
question.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT
from cortex.libs.utils.platform import get_config_dir

APP = "/Applications/Cortex.app"

ENDS_WITHIN = 20.0
"""Seconds that it gets to end in order once it has said that it will. It takes fifteen at
most, and nobody disturbs it meanwhile: it takes back what is open and closes its database."""
OBEYS_WITHIN = 5.0
"""Seconds after a signal to end."""
IS_GONE_WITHIN = 2.0
"""The same after it was ended by force."""
_LOOK = 0.5
_ANSWERS_WITHIN = 2.0

_LINES = re.compile(
    r"Cortex\.app/Contents/MacOS/Cortex( |$)"
    r"|-m cortex\.scripts\.run_dev( |$)"
    r"|-m cortex\.apps\.desktop_shell\.main( |$)"
    r"|/cortex-dev( |$)"
)
"""How the command line of a daemon looks. macOS may run the app from another place than the
one it is in. ``CortexNativeHost`` lies beside it and is none, and neither is an editor that has
one of these files open."""
_LOOKED_FOR = (
    rf"^{re.escape(APP)}/Contents/MacOS/Cortex( |$)",
    r"(^|/)python[0-9.]* -m cortex\.(scripts\.run_dev|apps\.desktop_shell\.main)( |$)",
)
"""The app, which has the daemon in it, and the daemon by itself."""

_DIRECTLY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
"""A proxy, set in the environment or for the whole Mac, knows no way to this Mac's own ports."""


@dataclass(frozen=True, slots=True)
class Stopped:
    """What came of it. A signal that was sent is no proof that anybody has ended."""

    outcome: Literal["stopped", "not running", "failed"]
    how: Literal["", "asked", "signalled", "killed"] = ""
    why: str = ""


class DaemonProcess:
    """Asks the system each time anew."""

    # -- the file with its number --------------------------------------------

    @staticmethod
    def file() -> Path:
        return get_config_dir() / "daemon.pid"

    @classmethod
    def write(cls) -> Path:
        """This process is the daemon now."""

        file = cls.file()
        file.parent.mkdir(parents=True, exist_ok=True)
        number, new = tempfile.mkstemp(prefix=".daemon.pid.", dir=file.parent)
        with os.fdopen(number, "w", encoding="utf-8") as writing:
            writing.write(f"{os.getpid()}\n")
        os.replace(new, file)
        return file

    @classmethod
    def remove(cls) -> None:
        """This process is the daemon no longer. Another one may have begun meanwhile, and what
        it has written stays."""

        if cls.written() == os.getpid():
            cls.file().unlink(missing_ok=True)

    @classmethod
    def written(cls) -> int | None:
        try:
            said = cls.file().read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return int(said) if said.isdecimal() and int(said) > 1 else None

    # -- who it is -----------------------------------------------------------

    def find(self) -> set[int]:
        """Every process that is surely the daemon. There may be one that has lost its ports and
        still has the camera."""

        found = {self.written()} - {None}
        for port in (WEBSOCKET_PORT, HTTP_API_PORT):
            found |= self._numbers("lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN")
        for line in _LOOKED_FOR:
            found |= self._numbers("pgrep", "-f", line)
        # Whoever asks is none, and neither is whoever has started them: the browser.
        found -= {os.getpid(), os.getppid()}
        return {number for number in found if number and _LINES.search(self._line(number))}

    def is_there(self) -> bool:
        """Somebody listens where programs connect to it."""

        return bool(self._numbers("lsof", "-ti", f"tcp:{WEBSOCKET_PORT}", "-sTCP:LISTEN"))

    # -- stopping it ---------------------------------------------------------

    def stop(self, key: str, note: Callable[[str], None]) -> Stopped:
        """Ask it to end, and wait. Only if it does not, tell it to with a signal, and end it by
        force if that does not help either."""

        asked = self.ask("POST", "/shutdown", key) in range(200, 300)
        if asked:
            note("The daemon ends in order")
            if self._is_gone(ENDS_WITHIN):
                return Stopped("stopped", "asked")
            note(f"It is still there after {ENDS_WITHIN:.0f} s")
        found = self.find()
        if not found:
            if self.ask("GET", "/health") is not None:
                return Stopped("failed", why="Somebody answers for Cortex, and nobody knows who.")
            return Stopped("stopped", "asked") if asked else Stopped("not running")
        self._signal(found, signal.SIGTERM, note)
        if self._is_gone(OBEYS_WITHIN):
            return Stopped("stopped", "signalled")
        self._signal(self.find(), signal.SIGKILL, note)
        if self._is_gone(IS_GONE_WITHIN):
            return Stopped("stopped", "killed")
        return Stopped("failed", why="Cortex has not ended. Open it to see how it is doing.")

    def ask(self, method: str, path: str, key: str = "", body: bytes | None = None) -> int | None:
        """The code of its answer, 0 if somebody is there and does not answer in time, or
        ``None`` if nobody is."""

        return self.answer(method, path, key, body)[0]

    def answer(
        self, method: str, path: str, key: str = "", body: bytes | None = None
    ) -> tuple[int | None, bytes]:
        """The same, and what it says."""

        headers = {"Content-Type": "application/json"} | ({"X-Cortex-Auth-Token": key} if key else {})
        request = urllib.request.Request(
            f"http://127.0.0.1:{HTTP_API_PORT}{path}", method=method, headers=headers,
            data=body if body is not None or method == "GET" else b"",
        )  # fmt: skip
        try:
            with _DIRECTLY.open(request, timeout=_ANSWERS_WITHIN) as answer:
                return int(answer.status), bytes(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, b""
        except urllib.error.URLError as error:
            return (None if isinstance(error.reason, ConnectionRefusedError) else 0), b""
        except OSError as error:
            return (None if isinstance(error, ConnectionRefusedError) else 0), b""

    def _is_gone(self, within: float) -> bool:
        until = self._now() + within
        while self.ask("GET", "/health") is not None or self.find():
            if self._now() >= until:
                return False
            self._wait(_LOOK)
        return True

    def _signal(self, whom: set[int], what: signal.Signals, note: Callable[[str], None]) -> None:
        for number in sorted(whom):
            try:
                self._kill(number, what)
            except ProcessLookupError:
                continue
            except PermissionError:
                note(f"{what.name} to {number} is not allowed")
            else:
                note(f"{what.name} to {number}")

    # -- the system ----------------------------------------------------------

    def _numbers(self, *command: str) -> set[int]:
        return {int(line) for line in self._run(*command).split() if line.isdecimal()}

    def _line(self, number: int) -> str:
        return self._run("ps", "-p", str(number), "-o", "command=").strip()

    def _run(self, *command: str) -> str:
        """What it has written, or nothing if it failed: nobody is found then, and nobody is
        touched."""

        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    def _kill(self, number: int, what: signal.Signals) -> None:
        os.kill(number, what)

    def _wait(self, seconds: float) -> None:
        time.sleep(seconds)

    def _now(self) -> float:
        return time.monotonic()


class PortTaken(RuntimeError):
    """Somebody is where the daemon wants to be. ``cortex`` is their number if it is a daemon
    itself, so that Cortex runs already."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.cortex = min(DaemonProcess().find(), default=None)
        who = f"Cortex runs already, as {self.cortex}" if self.cortex else "another program has it"
        super().__init__(f"Port {port} cannot be had: {who}")


__all__ = ["APP", "ENDS_WITHIN", "OBEYS_WITHIN", "DaemonProcess", "PortTaken", "Stopped"]

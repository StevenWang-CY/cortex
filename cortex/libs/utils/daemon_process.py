"""The daemon, seen by whoever is not the daemon: finding it, asking it something, stopping it.

The native host of the browser and ``run_dev`` do so, and the app if another Cortex is in its way. To
stop somebody else's process is the most dangerous thing they do, so nobody is touched who is not
surely the daemon. It is looked for
in three places: it writes its number into ``daemon.pid``, it listens on two ports of this Mac,
and its command line has certain words in it. Whoever is *connected* to those ports is a client, a
browser for instance, and nobody asks for them.

None of this says what a process is. A number may have been given to somebody else since, a port
may have been taken by another program, and the words also stand in the command line of a shell
that starts the daemon later, or of somebody who searches for it. So each one that is found has
to be the program itself: macOS is asked for its name, and what comes right after that has to be
what makes a daemon of it.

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
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Literal

from cortex.libs.auth import calling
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

_APP = re.compile(r"(^|/)Cortex\.app/Contents/MacOS/Cortex$")
"""The app, which has the daemon in it. macOS may run it from another place than the one it is in.
``CortexNativeHost`` lies beside it and is another program."""
_PYTHON = re.compile(r"(^|/)[Pp]ython[0-9.]*$")
_RUNS_IT = re.compile(
    r"( -[bBdEhiIOPqsSuvVx]+)* -m cortex\.(scripts\.run_dev|apps\.desktop_shell\.main)( |$)"
    r"| \S*/cortex-dev( |$)"
)
"""What comes after the name of a Python that runs the daemon by itself, or the app of a checkout."""
_LOOKED_FOR = (
    rf"^{re.escape(APP)}/Contents/MacOS/Cortex( |$)",
    r"[Pp]ython.* -m cortex\.(scripts\.run_dev|apps\.desktop_shell\.main)( |$)",
    r"/cortex-dev( |$)",
)
"""Words in the command lines of those that may be it."""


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
            found |= self._at(port)
        for words in _LOOKED_FOR:
            found |= self._numbers("pgrep", "-f", words)
        return {number for number in found if number and self._is_it(number)}

    def at(self, port: int) -> int | None:
        """The daemon that has this port, if it is one that has it."""

        there = self._at(port)
        # Of another account macOS names nobody. A Cortex that runs there has the port.
        return min(filter(self._is_it, there) if there else self.find(), default=None)

    def is_ours(self, port: int) -> bool:
        """Whether whoever listens there belongs to this account."""

        return bool(self._at(port))

    def _at(self, port: int) -> set[int]:
        return self._numbers("lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN")

    def _is_it(self, number: int) -> bool:
        """By the program that runs, and by what it was told first."""

        # Whoever asks is none, and neither is whoever has started them: the browser.
        if number in (os.getpid(), os.getppid()):
            return False
        program = self._said_of(number, "comm=")
        if _APP.search(program):
            return True
        line = self._said_of(number, "command=")
        told = line[len(program):] if line.startswith(program) else ""
        return bool(_PYTHON.search(program) and _RUNS_IT.match(told))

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

    def end_who_has(self, ports: Iterable[int], note: Callable[[str], None]) -> Stopped:
        """End whichever Cortex of this account listens on one of these ports, for one that wants to
        begin there.

        It may be an older version, which knows no key of today, or one that hangs. So nobody asks it
        anything: it gets a signal, and after that as long as one that has said that it will end. That
        it has let its ports go is not enough, for it may still be writing. Nobody else is looked for:
        whoever asks here is called the same, and one on other ports is in nobody's way.
        """

        whom = {number for port in ports for number in self._at(port) if self._is_it(number)}
        if not whom:
            return Stopped("not running")
        self._signal(whom, signal.SIGTERM, note)
        if self._have_ended(whom, ENDS_WITHIN):
            return Stopped("stopped", "signalled")
        self._signal(set(filter(self._is_it, whom)), signal.SIGKILL, note)
        if self._have_ended(whom, IS_GONE_WITHIN):
            return Stopped("stopped", "killed")
        return Stopped("failed", why="The other Cortex has not ended.")

    def is_there(self, key: str) -> bool:
        """Whether programs can connect to it. That somebody has its ports says nothing: Cortex is
        only who knows the key."""

        return calling.is_cortex("127.0.0.1", HTTP_API_PORT, key, within=_ANSWERS_WITHIN)

    def ask(self, method: str, path: str, key: str = "", body: bytes | None = None) -> int | None:
        """The code of its answer, 0 if somebody is there and does not answer in time, or
        ``None`` if nobody is."""

        return self.answer(method, path, key, body)[0]

    def answer(
        self, method: str, path: str, key: str = "", body: bytes | None = None
    ) -> tuple[int | None, bytes]:
        """The same, and what it says. Whoever cannot prove that they know the key does not get to
        see it, and counts as one that has refused it."""

        try:
            return calling.ask(
                "127.0.0.1", HTTP_API_PORT, method, path, key=key, body=body, within=_ANSWERS_WITHIN
            )
        except ConnectionRefusedError:
            return None, b""
        except calling.NotCortex:
            return HTTPStatus.UNAUTHORIZED, b""
        except OSError:
            return 0, b""

    def _is_gone(self, within: float) -> bool:
        return self._comes(lambda: self.ask("GET", "/health") is None and not self.find(), within)

    def _have_ended(self, whom: set[int], within: float) -> bool:
        """A number that somebody else has got meanwhile is none of them any more."""

        return self._comes(lambda: not any(map(self._is_it, whom)), within)

    def _comes(self, so: Callable[[], bool], within: float) -> bool:
        until = self._now() + within
        while not so():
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

    def _said_of(self, number: int, what: str) -> str:
        """``comm=`` is the program as it was called, and ``command=`` that with all it was told."""

        return self._run("ps", "-p", str(number), "-o", what).strip()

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

    def __init__(self, port: int, cortex: int | None) -> None:
        self.port, self.cortex = port, cortex
        who = f"Cortex runs already, as {cortex}" if cortex else "another program has it"
        super().__init__(f"Port {port} cannot be had: {who}")


__all__ = ["APP", "ENDS_WITHIN", "OBEYS_WITHIN", "DaemonProcess", "PortTaken", "Stopped"]

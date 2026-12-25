"""The whole program as a process of its own, as somebody has it: with the real daemon, in a home of
its own and on ports of its own. Only nobody sees it, because it draws off the screen, and it is
gone as soon as the tests are, however they end: ``held.py`` holds it.

A test does to it what is done to it on a Mac. macOS and a terminal send signals, a browser asks
over HTTP, the plug is pulled, and what a person does in its windows does ``hand.py``.
"""

from __future__ import annotations

import json
import os
import queue
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cortex
from cortex.apps.desktop_shell import mistakes
from cortex.libs.auth import AUTH_TOKEN_FILENAME
from cortex.tests.support.daemon import a_free_port
from cortex.tests.support.held import held_by

THE_PROGRAM = "cortex.apps.desktop_shell.main"
WITH_A_HAND = "cortex.tests.support.hand"
ONLY_OURS = "it ends nobody but whom the test has started"
"""For ``hand.py``, where the program is to end another one."""
_ROOT = Path(cortex.__file__).resolve().parents[1]
_LONG = 120.0
"""Seconds. A busy Mac may need many times what an idle one does. Where the disk is slow, the start after an
update that was cut off took more than forty."""
_ANSWERS = 10.0
"""Seconds within which macOS has answered whatever a program has asked it. What is there after that
has stayed behind."""


class Home:
    """Where one person has Cortex. ``new`` says that they have never opened it. ``around`` is for
    what belongs to the test, if that is not to lie in there too."""

    def __init__(self, folder: Path, *, new: bool = False, around: Path | None = None) -> None:
        self.folder, self.around = folder, around or folder / "tmp"
        self.support = folder / "Library" / "Application Support" / "Cortex"
        self.key = self.support / AUTH_TOKEN_FILENAME
        self.data = self.support / "Data"
        self.database = self.data / "cortex.sqlite3"
        self.logs = folder / "Library" / "Logs" / "Cortex"
        self.preferences = folder / "Library" / "Preferences" / "Cortex.ini"
        for one in (self.data, folder / "Library" / "Logs", self.preferences.parent, self.around):
            one.mkdir(parents=True, exist_ok=True)
        if not new:
            (self.data / ".onboarding_complete").write_text("completed 2\n")

    def rows(self, question: str) -> list[tuple[Any, ...]]:
        """What stands in the database, while nobody writes to it."""

        with sqlite3.connect(f"file:{self.database}?mode=ro", uri=True) as there:
            found = there.execute(question).fetchall()
        there.close()
        return found


class Program:
    """``planted`` are mistakes by the names they have in ``hand.py``. Without any and without a
    ``hand`` it is exactly what somebody opens."""

    def __init__(
        self, home: Home, *planted: str, hand: bool = False, ports: tuple[int, int] | None = None,
        **environment: str,
    ) -> None:
        self.home = home
        self.ports = self.http, self.socket = ports or (a_free_port(), a_free_port())
        module = WITH_A_HAND if hand or planted else THE_PROGRAM
        around = {
            **os.environ, "HOME": str(home.folder), "TMPDIR": str(home.around),
            "PYTHONPATH": os.pathsep.join([str(_ROOT), os.environ.get("PYTHONPATH", "")]),
            "CORTEX_API__PORT": str(self.http), "CORTEX_API__WS_PORT": str(self.socket),
            "CORTEX_STORAGE__PATH": str(home.data), **environment,
        }  # fmt: skip
        self.log_begins = len(self._log())
        self.began = time.monotonic()
        self._errors = (home.around / f"errors-{time.time_ns()}.txt").open("w+")
        self.process = subprocess.Popen(
            [*held_by(os.getpid()), sys.executable, "-m", module, *planted],
            cwd=home.folder, env=around, text=True, start_new_session=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._errors,
        )  # fmt: skip
        self.read = ""
        """What stood there when somebody looked last."""
        self._said: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._said.put(line.rstrip("\n"))

    # -- how it is ------------------------------------------------------------

    def ready(self) -> Program:
        """Come back once Cortex can be reached."""

        self.until(lambda: self.health().get("ready") is True, "it is ready")
        return self

    def until(self, so: Callable[[], bool], what: str, within: float = _LONG) -> None:
        end = time.monotonic() + within
        while not so():
            assert self.process.poll() is None, f"it has ended before {what}\n{self.told()}"
            assert time.monotonic() < end, f"it never happened that {what}\n{self.read}\n{self.told()}"
            time.sleep(0.02)

    def health(self) -> dict[str, Any]:
        code, said = self.ask("GET", "/health")
        return said if code == 200 and isinstance(said, dict) else {}

    def ask(self, method: str, path: str, what: object = None) -> tuple[int | None, Any]:
        """As a browser does, with the key of this home."""

        key = self.home.key
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.http}{path}", method=method,
            data=json.dumps(what or {}).encode() if method == "POST" else None,
            headers={
                "Content-Type": "application/json",
                "X-Cortex-Auth-Token": key.read_text().strip() if key.exists() else "",
            },
        )  # fmt: skip
        try:
            with urllib.request.urlopen(request, timeout=5) as answer:
                return answer.status, json.loads(answer.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, None
        except (OSError, ValueError):
            return None, None

    def _log(self) -> str:
        file = self.home.logs / "startup.log"
        return file.read_text("utf-8", "replace") if file.exists() else ""

    @property
    def log(self) -> str:
        """What this one has written down."""

        return self._log()[self.log_begins:]

    def told(self) -> str:
        """All there is to find out what went wrong."""

        self._errors.flush()
        errors = Path(self._errors.name).read_text("utf-8", "replace")
        return f"--- its log\n{self.log[-6000:]}\n--- its errors\n{errors[-4000:]}"

    # -- a hand in its windows ------------------------------------------------

    def does(self, *what: str) -> Any:
        """Something in ``hand.py``, and what came of it."""

        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(what) + "\n")
        self.process.stdin.flush()
        return self.says(what)

    def says(self, about: object = "anything") -> Any:
        """The next thing that ``hand.py`` has to say."""

        try:
            answer = json.loads(self._said.get(timeout=_LONG))
        except queue.Empty:
            raise AssertionError(f"it has not said {about}\n{self.told()}") from None
        assert "error" not in answer, f"{about}: {answer['error']}\n{self.told()}"
        return answer["done"]

    def reads(self, words: str, what: str = "words") -> None:
        """Wait until this stands in the window, or in the ``menu``."""

        def look() -> bool:
            self.read = str(self.does(what))
            return words in self.read

        self.until(look, f"{words!r} can be read")

    # -- its end ----------------------------------------------------------------

    def send(self, number: signal.Signals) -> Program:
        self.process.send_signal(number)
        return self

    def ends(self, within: float = _LONG) -> int:
        """Wait until it is gone. Returns the exit code."""

        try:
            code = self.process.wait(within)
        except subprocess.TimeoutExpired:
            self.kill()
            raise AssertionError(f"it is still there after {within} s\n{self.told()}") from None
        return code

    def kill(self) -> None:
        """Nobody has time for anything: the plug is pulled."""

        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
        self.process.wait()

    def in_order(self, *, ports: bool = True) -> list[str]:
        """What is not as it should be after somebody has quit. Nothing, if all is well. The next one
        may have its ``ports`` by now."""

        wrong = [f"port {port} is still open" for port in self.ports if ports and _is_open(port)]
        if (self.home.support / "daemon.pid").exists():
            wrong.append("daemon.pid is still there")
        if left := _left_of(self.process.pid):
            wrong.append(f"what it has started is still running: {left}")
        if (found := self.home.rows("PRAGMA quick_check")) != [("ok",)]:
            wrong.append(f"the database: {found}")
        if self.home.database.with_name("cortex.sqlite3-journal").exists():
            wrong.append("the database was not closed")
        log = self.log
        for word in ("Cortex daemon stopped", mistakes.NONE_AT_ALL):
            if word not in log:
                wrong.append(f"the log does not say {word!r}")
        wrong.extend(line for line in log.splitlines() if " ERROR " in line or " CRITICAL " in line)
        return wrong


def _is_open(port: int) -> bool:
    with socket.socket() as knock:
        knock.settimeout(0.3)
        return knock.connect_ex(("127.0.0.1", port)) == 0


def _left_of(group: int) -> str:
    """What is there of this group and stays. Whoever is quit just after the start has asked macOS
    something, and on a slow Mac that answers a little later, and ends."""

    end = time.monotonic() + _ANSWERS
    while _is_there(group):
        if time.monotonic() > end:
            return subprocess.run(
                ["ps", "-o", "command=", "-g", str(group)], capture_output=True, text=True, timeout=10
            ).stdout.strip() or "nobody can say what"
        time.sleep(0.02)
    return ""


def _is_there(group: int) -> bool:
    """Any process of this group."""

    try:
        os.killpg(group, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


__all__ = ["Home", "Program"]

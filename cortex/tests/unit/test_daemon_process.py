"""Who the daemon is, and how it is stopped. Nobody else is ever sent a signal."""

from __future__ import annotations

import os
import re
import signal
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT
from cortex.libs.utils import daemon_process
from cortex.libs.utils.daemon_process import (
    ENDS_WITHIN,
    OBEYS_WITHIN,
    DaemonProcess,
    Stopped,
)

APP = "/Applications/Cortex.app/Contents/MacOS/Cortex"
MOVED = "/private/var/folders/x/AppTranslocation/y/d/Cortex.app/Contents/MacOS/Cortex"
CHECKOUT = "/work/cortex/.venv/bin/python -m cortex.scripts.run_dev"
IN_PROCESS = "/work/cortex/.venv/bin/python -m cortex.apps.desktop_shell.main --in-process"
NATIVE_HOST = "/Applications/Cortex.app/Contents/MacOS/CortexNativeHost chrome-extension://abc/"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome --type=utility"
VIM = "/usr/bin/vim cortex/scripts/run_dev.py"


@dataclass
class System(DaemonProcess):
    """A Mac with these processes on it, and a clock that nobody waits for."""

    lines: dict[int, str] = field(default_factory=dict)
    listen: dict[int, set[int]] = field(default_factory=dict)
    """Who listens on a port."""
    connected: dict[int, set[int]] = field(default_factory=dict)
    """Who is connected to it."""
    number: int | None = None
    """What is in ``daemon.pid``."""
    answers: int | None = None
    """What it says when somebody asks it to end."""
    ends_after: float | None = None
    """Seconds after it has said yes."""
    obeys_after: float | None = None
    """The same after a signal that it can hear."""
    forbidden: bool = False

    def __post_init__(self) -> None:
        self.time = 0.0
        self.gone_at: float | None = None
        self.sent: list[tuple[float, int, signal.Signals]] = []
        self.keys: list[str] = []
        self.notes: list[str] = []

    def stops(self, key: str = "the key") -> Stopped:
        return self.stop(key, self.notes.append)

    # -- what it is asked --------------------------------------------------

    def written(self) -> int | None:  # type: ignore[override]
        return self.number

    def ask(self, method: str, path: str, key: str = "", body: bytes | None = None) -> int | None:
        there = self.answers is not None and not self._over()
        if path == "/shutdown" and there:
            self.keys.append(key)
            if self.answers == 200 and self.ends_after is not None:
                self.gone_at = self.time + self.ends_after
            return self.answers
        return 200 if there else None

    def _run(self, *command: str) -> str:
        there = {} if self._over() else self.lines
        match command:
            case ("lsof", "-ti", port, *only_who_listens):
                number = int(port.removeprefix("tcp:"))
                found = set(self.listen.get(number, ()))
                if only_who_listens != ["-sTCP:LISTEN"]:
                    found |= self.connected.get(number, set())
                found &= there.keys()
            case ("pgrep", "-f", wanted):
                found = {number for number, line in there.items() if re.search(wanted, line)}
            case ("ps", "-p", number, "-o", "command="):
                return there.get(int(number), "")
            case _:
                raise AssertionError(command)
        return "".join(f"{number}\n" for number in sorted(found))

    def _kill(self, number: int, what: signal.Signals) -> None:
        if self.forbidden:
            raise PermissionError(number)
        if self._over() or number not in self.lines:
            raise ProcessLookupError(number)
        self.sent.append((self.time, number, what))
        if what is signal.SIGKILL:
            self.gone_at = self.time
        elif self.obeys_after is not None:
            self.gone_at = self.time + self.obeys_after

    def _wait(self, seconds: float) -> None:
        self.time += seconds

    def _now(self) -> float:
        return self.time

    def _over(self) -> bool:
        return self.gone_at is not None and self.time >= self.gone_at


# -- who it is ---------------------------------------------------------------


@pytest.mark.parametrize("line", [APP, f"{APP} -psn_0_1", CHECKOUT, f"{CHECKOUT} --instead"])
def test_it_is_found_by_how_it_was_started(line: str) -> None:
    """It may have lost its ports and still have the camera."""

    assert System({7: line, 8: CHROME, 9: VIM}).find() == {7}


@pytest.mark.parametrize("line", [APP, MOVED, CHECKOUT, IN_PROCESS])
def test_it_is_found_by_its_port_and_by_its_number(line: str) -> None:
    assert System({7: line}, listen={WEBSOCKET_PORT: {7}}).find() == {7}
    assert System({7: line}, listen={HTTP_API_PORT: {7}}).find() == {7}
    assert System({7: line}, number=7).find() == {7}


def test_a_desktop_app_without_a_daemon_of_its_own_is_a_client() -> None:
    shell = System({7: IN_PROCESS.replace(" --in-process", "")}, connected={WEBSOCKET_PORT: {7}})
    assert shell.find() == set()


def test_whoever_is_only_connected_to_it_is_nobody_to_stop() -> None:
    """A browser, an editor and the desktop app hold the other end of the same connection."""

    there = System(
        {7: APP, 8: CHROME, 9: "/Applications/Visual Studio Code.app/Contents/MacOS/Electron"},
        listen={WEBSOCKET_PORT: {7}, HTTP_API_PORT: {7}},
        connected={WEBSOCKET_PORT: {7, 8, 9}, HTTP_API_PORT: {8}},
        answers=401, obeys_after=1,
    )  # fmt: skip
    assert there.find() == {7}
    there.stops()
    assert {number for _, number, _ in there.sent} == {7}


@pytest.mark.parametrize("line", [NATIVE_HOST, VIM, CHROME, f"{CHECKOUT}_helper", ""])
def test_a_number_or_a_port_that_belongs_to_somebody_else_by_now_is_not_enough(line: str) -> None:
    lines = {7: line} if line else {}
    there = System(lines, number=7, listen={WEBSOCKET_PORT: {7}}, answers=401)
    assert there.find() == set()
    assert there.stops().outcome == "failed"
    assert there.sent == []


def test_whoever_asks_is_not_the_daemon_and_neither_is_the_browser_that_started_them() -> None:
    lines = {os.getpid(): CHECKOUT, os.getppid(): CHECKOUT}
    assert System(lines, listen={WEBSOCKET_PORT: set(lines)}).find() == set()


# -- the file with its number -------------------------------------------------


def test_the_number_is_written_and_goes_only_if_it_is_still_ones_own() -> None:
    assert DaemonProcess.written() is None
    file = DaemonProcess.write()
    assert DaemonProcess.written() == os.getpid()
    assert file.stat().st_mode & 0o077 == 0
    assert [other for other in file.parent.iterdir() if other.name.startswith(".daemon")] == []
    file.write_text("4711\n", encoding="utf-8")
    DaemonProcess.remove()
    assert DaemonProcess.written() == 4711, "another one has begun meanwhile"
    DaemonProcess.write()
    DaemonProcess.remove()
    assert not file.exists()


@pytest.mark.parametrize("said", ["", "nonsense", "-7", "0", "1", "12 13"])
def test_a_file_that_says_something_else_says_nothing(said: str) -> None:
    file = DaemonProcess.write()
    file.write_text(said, encoding="utf-8")
    try:
        assert DaemonProcess.written() is None
    finally:
        file.unlink()


# -- stopping it --------------------------------------------------------------


def test_it_is_asked_with_the_key_and_left_in_peace_while_it_ends() -> None:
    there = System({7: APP}, answers=200, ends_after=14.0)
    assert there.stops() == Stopped("stopped", "asked")
    assert (there.keys, there.sent) == (["the key"], [])
    assert there.time >= 14.0


def test_a_signal_comes_only_after_the_time_it_gets_to_end_in_order() -> None:
    there = System({7: APP}, answers=200, obeys_after=1.0)
    assert there.stops() == Stopped("stopped", "signalled")
    [(at, number, what)] = there.sent
    assert (number, what) == (7, signal.SIGTERM)
    assert at >= ENDS_WITHIN


def test_it_is_ended_by_force_only_if_it_does_not_listen_to_a_signal() -> None:
    there = System({7: APP}, answers=200)
    assert there.stops() == Stopped("stopped", "killed")
    [(first, _, term), (second, _, kill)] = there.sent
    assert (term, kill) == (signal.SIGTERM, signal.SIGKILL)
    assert second - first >= OBEYS_WITHIN


def test_one_that_refuses_the_key_is_told_with_a_signal_at_once() -> None:
    """It ends in the same order then."""

    there = System({7: APP}, answers=401, obeys_after=1.0)
    assert there.stops("") == Stopped("stopped", "signalled")
    assert there.sent == [(0.0, 7, signal.SIGTERM)]


def test_one_that_has_no_ports_any_more_is_stopped_too() -> None:
    there = System({7: APP}, obeys_after=1.0)
    assert there.stops() == Stopped("stopped", "signalled")


def test_if_nobody_is_there_nobody_is_touched() -> None:
    there = System({8: CHROME, 9: VIM})
    assert there.stops() == Stopped("not running")
    assert there.sent == []


def test_it_is_not_said_to_have_ended_if_nobody_can_tell() -> None:
    answers_for_it = System({8: CHROME}, answers=401)
    assert answers_for_it.stops().outcome == "failed"
    not_allowed = System({7: APP}, answers=200, forbidden=True)
    assert not_allowed.stops().outcome == "failed"
    assert "SIGTERM to 7 is not allowed" in not_allowed.notes


# -- asking it something ------------------------------------------------------


@pytest.fixture
def port(monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    """Somebody who says "well" if the key is right, on a port of its own."""

    class Answers(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            right = self.headers.get("X-Cortex-Auth-Token") == "the key"
            self.send_response(200 if right else 401)
            self.end_headers()
            self.wfile.write(b"well" if right else b"")

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(daemon_process, "HTTP_API_PORT", server.server_port)
    yield server.server_port
    server.shutdown()
    server.server_close()
    thread.join(2)


def test_it_is_reached_whatever_proxy_is_set(port: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy knows no way to the ports of this Mac."""

    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    assert DaemonProcess().ask("POST", "/shutdown", "the key") == 200
    assert DaemonProcess().answer("POST", "/shutdown", "the key") == (200, b"well")
    assert DaemonProcess().ask("POST", "/shutdown", "") == 401


def test_nobody_there_is_another_thing_than_nobody_who_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    with socket.create_server(("127.0.0.1", 0)) as silent:
        monkeypatch.setattr(daemon_process, "HTTP_API_PORT", silent.getsockname()[1])
        monkeypatch.setattr(daemon_process, "_ANSWERS_WITHIN", 0.05)
        assert DaemonProcess().ask("GET", "/health") == 0
    assert DaemonProcess().ask("GET", "/health") is None

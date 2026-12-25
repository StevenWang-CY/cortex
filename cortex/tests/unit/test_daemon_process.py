"""Who the daemon is, and how it is stopped. Nobody else is ever sent a signal."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT
from cortex.libs.utils import daemon_process
from cortex.libs.utils.daemon_process import (
    ENDS_WITHIN,
    OBEYS_WITHIN,
    DaemonProcess,
    PortTaken,
    Stopped,
)
from cortex.tests.support.daemon import a_free_port
from cortex.tests.support.earlier import Earlier
from cortex.tests.support.greeting import KnowsTheKey

Line = tuple[str, ...]
"""A program as it was called, and what was given to it."""

PYTHON, BY_ITSELF = "/work/cortex/.venv/bin/python", ("-m", "cortex.scripts.run_dev")
APP: Line = ("/Applications/Cortex.app/Contents/MacOS/Cortex",)
MOVED: Line = ("/private/var/folders/x/AppTranslocation/y/d/Cortex.app/Contents/MacOS/Cortex",)
CHECKOUT: Line = (PYTHON, *BY_ITSELF)
APP_OF_A_CHECKOUT: Line = (PYTHON, "-m", "cortex.apps.desktop_shell.main")
SCRIPT: Line = (f"{PYTHON}3", "/work/cortex/.venv/bin/cortex-dev")
CHROME: Line = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--type=utility")
VIM: Line = ("/usr/bin/vim", "cortex/scripts/run_dev.py")

DAEMONS: dict[str, Line] = {
    "the installed app": APP,
    "as an older Finder starts it": (*APP, "-psn_0_1"),
    "the app of a checkout": APP_OF_A_CHECKOUT,
    "the daemon by itself": CHECKOUT,
    "instead of another one": (*CHECKOUT, "--instead"),
    "by the name of its script": SCRIPT,
    "from a folder with a space in its name": ("/My Projects/.venv/bin/python", *BY_ITSELF),
    "a Python that is found on the way": ("python3.11", *BY_ITSELF),
    "a Python that is told more": (PYTHON, "-u", "-I", *BY_ITSELF),
}
STRANGERS: dict[str, Line] = {
    "a shell that is to start it later": ("/bin/zsh", "-c", f"sleep 20; {' '.join(CHECKOUT)} ; true"),
    "a shell with the name of the app in it": ("/bin/zsh", "-c", f"open {APP[0]} ; true"),
    "somebody who reads its log": ("tail", "-f", "daemon.log", " ".join(CHECKOUT)),
    "what starts it": ("/opt/homebrew/bin/uv", "run", *CHECKOUT),
    "a program that has it as a word": (PYTHON, "-c", "print()", "/a/python -m cortex.scripts.run_dev"),
    "a test of it": (PYTHON, "-m", "pytest", "-k", "python -m cortex.scripts.run_dev"),
    "another module": (PYTHON, "-m", "cortex.scripts.run_dev_helper"),
    "an editor": VIM,
    "somebody who looks for it": ("grep", "-r", APP[0], "/work"),
    "the native host": (f"{APP[0]}NativeHost", "chrome-extension://abc/"),
    "the native host of a checkout": (PYTHON, "/work/cortex/scripts/native_host.py"),
    "a program beside another app of that name": (f"{APP[0]}/Helper",),
    "a browser": CHROME,
}


def _each(lines: dict[str, Line]) -> pytest.MarkDecorator:
    return pytest.mark.parametrize("line", lines.values(), ids=lines.keys())


@dataclass
class System(DaemonProcess):
    """A Mac with these processes on it, and a clock that nobody waits for."""

    lines: dict[int, Line] = field(default_factory=dict)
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
                found = {number for number, line in there.items() if re.search(wanted, " ".join(line))}
            case ("ps", "-p", number, "-o", what):
                line = there.get(int(number), ("",))
                return {"comm=": line[0], "command=": " ".join(line)}[what] + "\n"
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


@_each(DAEMONS)
def test_it_is_found_by_what_it_is(line: Line) -> None:
    """It may have lost its ports and still have the camera."""

    assert System({7: line, 8: CHROME, 9: VIM}).find() == {7}


@_each({**DAEMONS, "the app that macOS runs from another place": MOVED})
def test_it_is_found_by_its_port_and_by_its_number(line: Line) -> None:
    assert System({7: line}, listen={WEBSOCKET_PORT: {7}}).find() == {7}
    assert System({7: line}, listen={HTTP_API_PORT: {7}}).find() == {7}
    assert System({7: line}, number=7).find() == {7}


def test_whoever_is_only_connected_to_it_is_nobody_to_stop() -> None:
    """A browser, an editor and the desktop app hold the other end of the same connection."""

    there = System(
        {7: APP, 8: CHROME, 9: ("/Applications/Visual Studio Code.app/Contents/MacOS/Electron",)},
        listen={WEBSOCKET_PORT: {7}, HTTP_API_PORT: {7}},
        connected={WEBSOCKET_PORT: {7, 8, 9}, HTTP_API_PORT: {8}},
        answers=401, obeys_after=1,
    )  # fmt: skip
    assert there.find() == {7}
    there.stops()
    assert {number for _, number, _ in there.sent} == {7}


@_each({**STRANGERS, "nobody": ()})
def test_nobody_is_taken_for_it_who_only_has_its_words_its_number_or_its_port(line: Line) -> None:
    """A number may have been given to somebody else since, and a port taken by another program."""

    there = System({7: line} if line else {}, number=7, listen={WEBSOCKET_PORT: {7}}, answers=401)
    assert there.find() == set()
    assert there.stops().outcome == "failed"
    assert there.sent == []


@pytest.mark.skipif(sys.platform != "darwin", reason="only a Mac has these programs")
def test_macos_says_what_a_program_is(tmp_path: Path) -> None:
    """Real processes, which nobody signals but the one who has started them.

    The one that looks like the daemon only sleeps. It runs without the packages of this Python
    and in a home of its own: whatever goes wrong here, no Cortex begins.
    """

    module = tmp_path / "cortex" / "scripts" / "run_dev.py"
    module.parent.mkdir(parents=True)
    for package in (module.parent, module.parent.parent):
        (package / "__init__.py").touch()
    module.write_text("print('asleep', flush=True)\nimport time\ntime.sleep(30)\n")
    words, wait = " ".join((sys.executable, *BY_ITSELF)), "import time; time.sleep(30)"
    strangers = {
        "a shell": ("/bin/sh", "-c", f"sleep 30; {words} ; true"),
        "a reader": ("/usr/bin/tail", "-f", "/dev/null", words),
        "another program": (sys.executable, "-c", wait, words, APP[0]),
    }
    started = {
        name: subprocess.Popen(
            line, cwd=tmp_path, env={"HOME": str(tmp_path)}, text=True, start_new_session=True,
            stdout=subprocess.DEVNULL if name in strangers else subprocess.PIPE,
        )
        for name, line in {**strangers, "the daemon": (sys.executable, "-S", *BY_ITSELF)}.items()
    }  # fmt: skip
    numbers = {process.pid: name for name, process in started.items()}
    try:
        said = started["the daemon"].stdout
        assert said is not None and said.readline() == "asleep\n", "it is not the one from here"
        end = time.monotonic() + 10
        while not (found := {numbers.get(number) for number in DaemonProcess().find()} - {None}):
            assert time.monotonic() < end, "nobody was found"
            time.sleep(0.05)
        assert found == {"the daemon"}
    finally:
        for process in started.values():
            os.killpg(process.pid, signal.SIGKILL)  # The shell has started somebody too.
            process.communicate()


def test_whoever_asks_is_not_the_daemon_and_neither_is_the_browser_that_started_them() -> None:
    lines = {os.getpid(): CHECKOUT, os.getppid(): CHECKOUT}
    assert System(lines, listen={WEBSOCKET_PORT: set(lines)}).find() == set()


# -- who has a port ------------------------------------------------------------


def test_a_port_belongs_to_whoever_listens_there_and_to_no_other_cortex() -> None:
    there = System({10: APP, 20: VIM, 30: CHECKOUT}, listen={HTTP_API_PORT: {30}, 4000: {20}})
    assert there.at(HTTP_API_PORT) == 30
    assert there.at(4000) is None, "there are two, and neither has this one"
    assert str(PortTaken(4000, there.at(4000))) == "Port 4000 cannot be had: another program has it"
    assert "Cortex runs already, as 30" in str(PortTaken(HTTP_API_PORT, there.at(HTTP_API_PORT)))


def test_of_another_account_macos_names_nobody_and_a_cortex_that_runs_there_has_it() -> None:
    assert System({10: APP}).at(HTTP_API_PORT) == 10
    assert System({20: VIM}).at(HTTP_API_PORT) is None


def test_whoever_macos_names_belongs_to_this_account() -> None:
    there = System({7: APP, 8: CHROME}, listen={HTTP_API_PORT: {7}}, connected={WEBSOCKET_PORT: {8}})
    assert there.is_ours(HTTP_API_PORT)
    assert not there.is_ours(WEBSOCKET_PORT), "whoever is connected to somebody does not listen"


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


# -- one that is in the way ----------------------------------------------------


PORTS = 1234, 1235


def gives_way(there: System) -> Stopped:
    return there.end_who_has(PORTS, there.notes.append)


@_each({**DAEMONS, "the app that macOS runs from another place": MOVED})
def test_whoever_has_the_ports_is_told_with_a_signal_and_gets_the_time_to_put_everything_away(line: Line) -> None:
    """An older one knows no key of today, so nobody asks it anything."""

    there = System({7: line}, listen=dict.fromkeys(PORTS, {7}), answers=401, obeys_after=ENDS_WITHIN - 1)
    assert gives_way(there) == Stopped("stopped", "signalled")
    assert (there.sent, there.keys) == ([(0.0, 7, signal.SIGTERM)], [])
    assert there.time >= ENDS_WITHIN - 1, "it is not enough that it has let its ports go"


def test_one_that_does_not_obey_is_ended_by_force_and_not_before_its_time_is_over() -> None:
    there = System({7: APP}, listen={PORTS[1]: {7}})
    assert gives_way(there) == Stopped("stopped", "killed")
    assert [(number, what) for _, number, what in there.sent] == [(7, signal.SIGTERM), (7, signal.SIGKILL)]
    assert there.sent[1][0] >= ENDS_WITHIN


@_each(STRANGERS)
def test_no_other_program_has_to_make_room_whatever_it_is_called(line: Line) -> None:
    there = System({7: line}, listen=dict.fromkeys(PORTS, {7}), number=7)
    assert gives_way(there) == Stopped("not running") and there.sent == []


def test_a_cortex_that_is_in_nobodys_way_stays() -> None:
    """One on other ports, one that is only connected to these, and whoever asks."""

    there = System(
        {7: APP, 8: CHECKOUT, 9: APP, os.getpid(): APP},
        listen={**dict.fromkeys(PORTS, {7, os.getpid()}), HTTP_API_PORT: {8}},
        connected={PORTS[0]: {9}}, number=8, obeys_after=1.0,
    )  # fmt: skip
    assert gives_way(there) == Stopped("stopped", "signalled")
    assert {number for _, number, _ in there.sent} == {7}


def test_somebody_who_has_got_its_number_meanwhile_is_not_touched() -> None:
    there = System({7: APP}, listen={PORTS[0]: {7}})
    waits = there._wait

    def wait(seconds: float) -> None:
        waits(seconds)
        there.lines[7] = VIM

    there._wait = wait  # type: ignore[method-assign]
    assert gives_way(there) == Stopped("stopped", "signalled")
    assert [what for *_, what in there.sent] == [signal.SIGTERM]


def test_one_that_nobody_can_end_has_not_ended() -> None:
    there = System({7: APP}, listen={PORTS[0]: {7}}, forbidden=True)
    assert gives_way(there).outcome == "failed"


@pytest.mark.skipif(sys.platform != "darwin", reason="only a Mac has these programs")
def test_an_earlier_version_ends_in_order_and_its_neighbour_stays(tmp_path: Path) -> None:
    """Real processes, which macOS calls by the name of the app."""

    ports = a_free_port(), a_free_port()
    earlier = Earlier(tmp_path / "earlier", ports)
    beside = Earlier(tmp_path / "beside", (a_free_port(), a_free_port()))
    notes: list[str] = []
    try:
        assert DaemonProcess().at(ports[0]) == earlier.number
        assert DaemonProcess().end_who_has(ports, notes.append) == Stopped("stopped", "signalled")
        assert earlier.day.read_text() == "written down" and beside.runs
        assert notes == [f"SIGTERM to {earlier.number}"]
        assert DaemonProcess().end_who_has(ports, notes.append) == Stopped("not running")
    finally:
        earlier.kill()
        beside.kill()


@pytest.mark.skipif(sys.platform != "darwin", reason="only a Mac has these programs")
def test_no_test_can_end_a_cortex_that_none_has_started() -> None:
    """Whoever runs this may have one open."""

    asked = ["/bin/sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"]
    number = int(subprocess.run(asked, capture_output=True, text=True, timeout=5).stdout)
    try:
        with pytest.raises(PermissionError):
            DaemonProcess()._kill(number, signal.SIGTERM)
        os.kill(number, 0)
    finally:
        os.kill(number, signal.SIGKILL)


# -- asking it something ------------------------------------------------------


class There(KnowsTheKey):
    """Somebody who says "well" if the key is right."""

    key = "the key"
    shown: list[str | None] = []

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.shown.append(shown := self.headers.get("X-Cortex-Auth-Token"))
        self.says(200, b"well") if shown == self.key else self.says(401)


@pytest.fixture
def there(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[There]]:
    """On a port of its own."""

    class Handler(There):
        shown: list[str | None] = []

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(daemon_process, "HTTP_API_PORT", server.server_port)
    yield Handler
    server.shutdown()
    server.server_close()
    thread.join(2)


def test_it_is_reached_whatever_proxy_is_set(
    there: type[There], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A proxy knows no way to the ports of this Mac."""

    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    assert DaemonProcess().ask("POST", "/shutdown", "the key") == 200
    assert DaemonProcess().answer("POST", "/shutdown", "the key") == (200, b"well")
    assert DaemonProcess().ask("POST", "/shutdown", "") == 401
    assert DaemonProcess().is_there("the key")


def test_whoever_only_has_its_ports_learns_nothing_and_is_not_it(there: type[There]) -> None:
    """A program of another account, while Cortex does not run. It would not end if it was asked."""

    there.key = "another one"
    assert DaemonProcess().ask("POST", "/shutdown", "the key") == 401
    assert not DaemonProcess().is_there("the key")
    assert there.shown == []
    assert not DaemonProcess().is_there(""), "without a key nobody can tell"


def test_nobody_there_is_another_thing_than_nobody_who_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    with socket.create_server(("127.0.0.1", 0)) as silent:
        monkeypatch.setattr(daemon_process, "HTTP_API_PORT", silent.getsockname()[1])
        monkeypatch.setattr(daemon_process, "_ANSWERS_WITHIN", 0.05)
        assert DaemonProcess().ask("GET", "/health") == 0
    assert DaemonProcess().ask("GET", "/health") is None

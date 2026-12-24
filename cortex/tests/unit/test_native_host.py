"""One question from the browser, and always one answer that the extension understands."""

from __future__ import annotations

import io
import json
import os
import select
import socket
import struct
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from cortex.libs.auth import load_or_create_token
from cortex.libs.schemas.native_messaging import validate_native_response
from cortex.libs.utils import daemon_process
from cortex.libs.utils.daemon_process import DaemonProcess, Stopped
from cortex.scripts import native_host

ROOT = Path(__file__).resolve().parents[3]
Asks = Callable[[bytes], dict[str, Any]]


def framed(question: bytes) -> bytes:
    return struct.pack("<I", len(question)) + question


@pytest.fixture(autouse=True)
def _a_log_of_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(native_host, "LOG", tmp_path / "logs" / "native-host.log")


@pytest.fixture
def asks(monkeypatch: pytest.MonkeyPatch) -> Asks:
    """Write these bytes as the browser does, and read what comes back."""

    def ask(raw: bytes) -> dict[str, Any]:
        output = io.BytesIO()
        monkeypatch.setattr(native_host.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
        monkeypatch.setattr(native_host.sys, "stdout", SimpleNamespace(buffer=output))
        native_host.main()
        said = output.getvalue()
        assert struct.unpack("<I", said[:4])[0] == len(said) - 4
        answer: dict[str, Any] = json.loads(said[4:])
        return answer

    return ask


# -- questions and answers ----------------------------------------------------


def test_whether_cortex_runs(asks: Asks, monkeypatch: pytest.MonkeyPatch) -> None:
    for there, told in (True, "running"), (False, "stopped"):
        monkeypatch.setattr(native_host, "is_running", lambda there=there: there)
        assert asks(framed(b'{"command":"status"}')) == {"command": "status", "status": told}


@pytest.mark.parametrize(
    ("raw", "error"),
    [
        (b"\x10\x00", "native_message_truncated_header"),
        (framed(b'{"command":"status"}')[:-5], "native_message_truncated_payload"),
        (struct.pack("<I", 65_537), "native_message_too_large"),
        (framed(b"{no json"), "invalid_message"),
        (framed(b'["launch"]'), "invalid_message"),
        (framed(b"\xff\xfe"), "invalid_message"),
        (framed(b"{}"), "invalid_message"),
        (framed(b'{"command":"erase"}'), "invalid_message"),
        (framed(b'{"command":"launch","project_root":"/tmp"}'), "invalid_message"),
        (framed(b'{"command":"raise_dashboard"}'), "invalid_message"),
    ],
)
def test_what_nobody_understands_does_nothing_and_is_answered(
    asks: Asks, monkeypatch: pytest.MonkeyPatch, raw: bytes, error: str
) -> None:
    monkeypatch.setattr(native_host, "answer_to", lambda _: pytest.fail("somebody has done it"))
    answer = asks(raw)
    assert (answer["command"], answer["status"], answer["error"]) == ("error", "error", error)


def test_a_length_that_makes_no_sense_is_answered_although_nothing_follows(tmp_path: Path) -> None:
    """The browser keeps the pipe open. Whoever wanted to read all of it would wait for ever."""

    host = subprocess.Popen(
        [sys.executable, "-m", "cortex.scripts.native_host"], cwd=ROOT,
        env={**os.environ, "HOME": str(tmp_path), "PYTHONPATH": os.pathsep.join(sys.path)},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )  # fmt: skip
    try:
        assert host.stdin is not None and host.stdout is not None
        host.stdin.write(struct.pack("<I", 2**32 - 1))
        host.stdin.flush()
        assert select.select([host.stdout], [], [], 10)[0], "it waits for the rest"
        [length] = struct.unpack("<I", host.stdout.read(4))
        assert json.loads(host.stdout.read(length))["error"] == "native_message_too_large"
        assert host.wait(timeout=5) == 0
    finally:
        host.kill()
        host.communicate(timeout=5)


def test_there_is_an_answer_also_if_not_even_the_form_of_one_is_known(
    asks: Asks, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: object) -> None:
        raise ImportError("/Users/somebody/private")

    monkeypatch.setattr(native_host, "is_running", lambda: False)
    monkeypatch.setattr(native_host, "send", broken)
    assert asks(framed(b'{"command":"status"}')) == {
        "command": "error", "status": "error", "error": "native_host_initialization_failed",
    }  # fmt: skip


def test_nothing_but_the_answer_is_loaded_for_a_question() -> None:
    """It is started anew each time, and the extension waits for it."""

    looks = (
        "import sys, cortex.scripts.native_host, cortex.libs.schemas.native_messaging;"
        "print(*sorted(name for name in sys.modules if name.split('.')[0] in"
        " ('numpy', 'fastapi', 'uvicorn', 'anthropic', 'objc', 'AppKit')"
        " or name in ('cortex.libs.config.settings', 'cortex.libs.schemas.api',"
        " 'cortex.services.runtime_daemon')))"
    )
    done = subprocess.run(
        [sys.executable, "-c", looks], cwd=ROOT, check=True, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}, timeout=20,
    )  # fmt: skip
    assert done.stdout.split() == []


@pytest.mark.parametrize(
    "answer",
    [
        {"command": "get_key", "status": "ok", "token": "ab" * 32},
        {"command": "get_key", "status": "ok", "key": "short"},
        {"command": "status", "status": "probably"},
        {"status": "ok"},
    ],
)
def test_an_answer_that_the_extension_would_not_understand_is_none(answer: object) -> None:
    with pytest.raises(ValueError):
        validate_native_response(answer)


# -- the key, the window, the end ----------------------------------------------


def test_the_key_is_handed_over_and_never_written_into_the_log(asks: Asks) -> None:
    answer = asks(framed(b'{"command":"get_key"}'))
    key = load_or_create_token()
    assert answer == {"command": "get_key", "status": "ok", "key": key}
    said = native_host.LOG.read_text(encoding="utf-8")
    assert "get_key: ok" in said and key not in said


def test_an_extension_of_a_version_up_to_0_6_gets_none(asks: Asks) -> None:
    """It goes on running until the browser is quit, and shows whatever it gets to whoever listens."""

    key = load_or_create_token()
    answer = asks(framed(b'{"command":"get_auth_token"}'))
    assert (answer["command"], answer["error"]) == ("error", "invalid_message")
    assert key not in str(answer)


@pytest.mark.parametrize(
    ("code", "said", "opens", "why"),
    [
        (200, b'{"raised": true}', None, None),
        (200, b'{"raised": false}', None, "Cortex has no window that could come to the front"),
        (200, b"{", None, "Cortex has no window that could come to the front"),
        (200, b"[]", None, "Cortex has no window that could come to the front"),
        (401, b"", "", None),
        (403, b"", "", None),
        (401, b"", "Unable to find application", "Unable to find application"),
        (500, b"", None, "Cortex answered 500"),
        (None, b"", None, "Cortex is not running"),
    ],
)
def test_the_window_comes_forward_or_the_extension_hears_why_not(
    asks: Asks, monkeypatch: pytest.MonkeyPatch, code: int | None, said: bytes, opens: str | None,
    why: str | None,
) -> None:
    """If Cortex does not let this browser in, macOS opens it: "Open Cortex" is the only button
    there is then. ``opens`` is what macOS says to that, or nobody asks it."""

    asked: list[tuple[object, ...]] = []
    opened: list[tuple[str, ...]] = []

    def answer(self: DaemonProcess, *what: object) -> tuple[int | None, bytes]:
        asked.append(what)
        return code, said

    def start(*command: str) -> str:
        opened.append(command)
        return opens or ""

    monkeypatch.setattr(DaemonProcess, "answer", answer)
    monkeypatch.setattr(native_host, "_start", start)
    key = load_or_create_token()
    told = asks(framed(b'{"command":"raise_dashboard","target":"connections"}'))
    assert (told["status"], told.get("error")) == ("ok" if why is None else "error", why)
    assert asked == [("POST", "/dashboard/raise", key, b'{"target": "connections"}')]
    assert opened == ([] if opens is None else [("open", "/Applications/Cortex.app")])


def test_the_window_of_the_app_comes_to_the_front_and_not_only_onto_the_screen(
    asks: Asks, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS lets a program come forward that somebody opens. One that wants to by itself stays
    behind the browser."""

    opened: list[tuple[str, ...]] = []
    monkeypatch.setattr(DaemonProcess, "answer", lambda *_: (200, b'{"raised": true}'))
    monkeypatch.setattr(native_host, "is_packaged", lambda: True)
    monkeypatch.setattr(native_host, "_start", lambda *command: opened.append(command) or "")
    assert asks(framed(b'{"command":"raise_dashboard","target":"dashboard"}'))["status"] == "ok"
    assert opened == [("open", "/Applications/Cortex.app")]


@pytest.mark.parametrize(
    ("came_of_it", "answer"),
    [
        (Stopped("stopped", "asked"), {"command": "stop", "status": "stopped"}),
        (Stopped("not running"), {"command": "stop", "status": "stopped"}),
        (
            Stopped("failed", why="Cortex has not ended."),
            {"command": "stop", "status": "error", "error": "Cortex has not ended."},
        ),
    ],
)
def test_it_is_said_to_have_stopped_only_if_it_has(
    asks: Asks, monkeypatch: pytest.MonkeyPatch, came_of_it: Stopped, answer: dict[str, str]
) -> None:
    monkeypatch.setattr(DaemonProcess, "stop", lambda self, key, note: came_of_it)
    assert asks(framed(b'{"command":"stop"}')) == answer


# -- starting it ----------------------------------------------------------------


class Start:
    """What is started, and when Cortex can be reached then."""

    def __init__(self, patch: pytest.MonkeyPatch, *, installed: bool, packaged: bool) -> None:
        self.started: list[tuple[str, ...]] = []
        self.fails = ""
        self.looks = 0
        self.there_after: int | None = 2
        self.time = 0.0
        patch.setattr(native_host, "is_installed", lambda: installed)
        patch.setattr(native_host, "is_packaged", lambda: packaged)
        patch.setattr(native_host, "is_running", self._is_running)
        patch.setattr(native_host.subprocess, "run", self._run)
        patch.setattr(native_host.time, "sleep", self._sleep)
        patch.setattr(native_host.time, "monotonic", lambda: self.time)

    def _is_running(self) -> bool:
        self.looks += 1
        return self.there_after is not None and self.looks > self.there_after

    def _run(self, command: tuple[str, ...], **_: object) -> object:
        self.started.append(tuple(command))
        return SimpleNamespace(returncode=int(bool(self.fails)), stdout="", stderr=self.fails)

    def _sleep(self, seconds: float) -> None:
        self.time += seconds


def test_the_app_in_applications_is_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    for packaged in (True, False):
        start = Start(monkeypatch, installed=True, packaged=packaged)
        assert native_host.launch() == {"status": "launched"}
        assert start.started == [("open", "/Applications/Cortex.app")]


def test_an_app_that_lies_elsewhere_is_opened_by_its_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """The host inside it must never start itself with the command line of a checkout."""

    start = Start(monkeypatch, installed=False, packaged=True)
    assert native_host.launch() == {"status": "launched"}
    assert start.started == [("open", "-b", "com.cortex.daemon")]
    start.there_after, start.fails = None, "Unable to find application"
    failed = native_host.launch()
    assert failed["status"] == "error" and "/Applications" in str(failed["error"])
    assert validate_native_response({"command": "launch", **failed}).status == "error"


def test_a_checkout_is_started_in_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """There it has permissions of its own, and not those of the browser."""

    start = Start(monkeypatch, installed=False, packaged=False)
    assert native_host.launch() == {"status": "launched"}
    [(program, _, script)] = start.started
    assert program == "osascript"
    assert 'tell application "Terminal" to do script' in script
    assert f"cd {ROOT}" in script and "-m cortex.apps.desktop_shell.main" in script


def test_nobody_starts_it_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    start = Start(monkeypatch, installed=True, packaged=True)
    start.there_after = 0
    assert native_host.launch() == {"status": "already_running"}
    assert start.started == []


def test_cortex_is_opened_also_if_somebody_else_has_its_ports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It can say what is in its way. That somebody can be reached there says nothing about it."""

    load_or_create_token()
    with socket.create_server(("127.0.0.1", 0)) as somebody:
        monkeypatch.setattr(daemon_process, "HTTP_API_PORT", somebody.getsockname()[1])
        monkeypatch.setattr(daemon_process, "WEBSOCKET_PORT", somebody.getsockname()[1])
        monkeypatch.setattr(daemon_process, "_ANSWERS_WITHIN", 0.05)
        is_running = native_host.is_running
        assert not is_running()
        start = Start(monkeypatch, installed=True, packaged=True)
        monkeypatch.setattr(native_host, "is_running", is_running)
        assert native_host.launch()["status"] == "timeout"
    assert start.started == [("open", "/Applications/Cortex.app")]


def test_it_is_not_said_to_have_begun_before_programs_can_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = Start(monkeypatch, installed=True, packaged=True)
    start.there_after = None
    late = native_host.launch()
    assert late["status"] == "timeout"
    assert start.time >= native_host.APP_BEGINS_WITHIN
    assert validate_native_response({"command": "launch", **late}).status == "timeout"


# -- the log ---------------------------------------------------------------------


def test_the_log_never_grows_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(native_host, "_LOG_BYTES", 200)
    for number in range(40):
        native_host.log(f"line {number}")
    files = sorted(native_host.LOG.parent.iterdir())
    assert [file.name for file in files] == [
        "native-host.log", "native-host.log.1", "native-host.log.2"
    ]  # fmt: skip
    assert "line 39" in files[0].read_text(encoding="utf-8")
    assert all(file.stat().st_size < 300 for file in files)
    assert files[0].stat().st_mode & 0o077 == 0


def test_a_log_that_cannot_be_written_is_no_reason_not_to_answer(
    asks: Asks, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "file").write_text("", encoding="utf-8")
    monkeypatch.setattr(native_host, "LOG", tmp_path / "file" / "native-host.log")
    monkeypatch.setattr(native_host, "is_running", lambda: False)
    assert asks(framed(b'{"command":"status"}'))["status"] == "stopped"

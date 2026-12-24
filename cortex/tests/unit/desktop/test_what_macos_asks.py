"""macOS says that the program has begun, and for whom, that somebody wants it back, and that it is
to go. Its events here are real ones, made by the test."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("AppKit")

from Foundation import NSAppleEventDescriptor

from cortex.apps.desktop_shell.app import mac
from cortex.libs.schemas.realtime import MacNews


class Program:
    def __init__(self) -> None:
        self.heard: list[str] = []

    def begins(self, *, at_login: bool) -> None:
        self.heard.append("begins, at login" if at_login else "begins")

    def comes_back(self) -> None:
        self.heard.append("comes back")

    def show_settings(self) -> None:
        self.heard.append("settings")

    def hear(self, news: MacNews, *, waits: bool) -> None: ...

    def quit(self) -> None:
        self.heard.append("quits")


@pytest.fixture
def program() -> Program:
    return Program()


@pytest.fixture
def asked(program: Program) -> Any:
    one = mac._Asked.alloc().init()
    one.program = program
    return one


def _code(four: bytes) -> int:
    return int.from_bytes(four, "big")


def _opened(why: bytes | None) -> Any:
    """What macOS sends to a program that it has started, with the reason if it gives one."""

    event = NSAppleEventDescriptor.appleEventWithEventClass_eventID_targetDescriptor_returnID_transactionID_(
        _code(b"aevt"), _code(b"oapp"), None, -1, 0
    )
    if why is not None:
        reason = NSAppleEventDescriptor.descriptorWithEnumCode_(_code(why))
        event.setParamDescriptor_forKeyword_(reason, _code(b"prdt"))
    return event


@pytest.mark.parametrize(("event", "heard"), [
    (_opened(b"lgit"), "begins, at login"), (_opened(None), "begins"), (_opened(b"xyzw"), "begins"),
    (None, "begins"),
])  # fmt: skip
def test_who_has_logged_in_has_not_asked_for_a_window(
    asked: Any, program: Program, monkeypatch: pytest.MonkeyPatch, event: Any, heard: str
) -> None:
    manager = SimpleNamespace(currentAppleEvent=lambda: event)
    monkeypatch.setattr(mac, "NSAppleEventManager", SimpleNamespace(sharedAppleEventManager=lambda: manager))
    asked.applicationDidFinishLaunching_(None)
    assert program.heard == [heard]


def test_the_dock_brings_it_back(asked: Any, program: Program) -> None:
    for has_windows in (False, True):
        shown = asked.applicationShouldHandleReopen_hasVisibleWindows_(None, has_windows)
        assert shown is False, "macOS has nothing to open itself"
    assert program.heard == ["comes back", "comes back"]


def test_macos_waits_when_it_is_to_go(asked: Any, program: Program) -> None:
    assert asked.applicationShouldTerminate_(None) == mac._LATER
    assert asked.waits and program.heard == ["quits"]

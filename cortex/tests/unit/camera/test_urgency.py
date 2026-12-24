"""Calls into macOS that take long are made aside, and hold up nobody but who has asked."""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

import pytest

from cortex.services.camera import urgency
from cortex.services.camera.urgency import AT_FIRST, BACKGROUND, UTILITY, Aside, awake

if sys.platform != "darwin":
    pytest.skip("asks macOS", allow_module_level=True)

import Foundation


class Watch:
    """A clock that a test plays, and how urgent each call was."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 100.0
        self.classes: list[int] = []
        self.held: list[bool] = []
        self.lasts = 0.01
        monkeypatch.setattr(urgency.time, "monotonic", lambda: self.now)
        self.aside = Aside()
        self.aside._queue = self  # type: ignore[assignment]

    def addOperation_(self, work: Any) -> None:  # noqa: N802
        self.classes.append(work.qualityOfService())
        self.held.append(work.invocation().argumentsRetained())
        self.now += self.lasts
        work.start()

    def call(self) -> int:
        self.aside.call(Foundation.NSArray.array(), b"count")
        return self.classes[-1]


def test_it_begins_quickly_and_then_spares_the_battery(monkeypatch: pytest.MonkeyPatch) -> None:
    watch = Watch(monkeypatch)
    assert watch.call() == UTILITY
    watch.now += AT_FIRST
    assert watch.call() == BACKGROUND


def test_once_a_call_was_late_all_that_follow_are_made_faster(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Or somebody who watches their breath would see it stop every few seconds."""

    watch = Watch(monkeypatch)
    watch.now += AT_FIRST
    watch.lasts = 0.05
    assert watch.call() == watch.call() == BACKGROUND
    watch.lasts = 0.2
    assert watch.call() == BACKGROUND
    watch.lasts = 0.02
    assert watch.call() == UTILITY
    watch.now += 300
    assert watch.call() == UTILITY


def test_that_the_very_first_call_takes_long_says_nothing_about_this_mac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Vision has to be loaded for it."""

    watch = Watch(monkeypatch)
    watch.lasts = 0.6
    assert watch.call() == UTILITY
    watch.now += AT_FIRST
    watch.lasts = 0.02
    assert watch.call() == BACKGROUND


def test_nothing_that_a_call_needs_is_gone_before_it_is_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The one who has asked holds it as well, but macOS does not know that."""

    watch = Watch(monkeypatch)
    watch.call()
    assert watch.held == [True]


def test_what_the_method_says_is_there_when_it_is_through() -> None:
    letters = Foundation.NSMutableArray.array()
    Aside().call(letters, b"addObject:", "a")
    assert list(letters) == ["a"]


def test_the_rest_of_the_program_goes_on_meanwhile() -> None:
    """The thread that makes the call does not need Python, and the one that waits lets go of it."""

    ticks, over = [0], threading.Event()

    def tick() -> None:
        while not over.is_set():
            ticks[0] += 1
            time.sleep(0.001)

    ticking = threading.Thread(target=tick)
    ticking.start()
    began = time.monotonic()
    Aside().call(Foundation.NSThread, b"sleepForTimeInterval:", 1.0)
    assert time.monotonic() - began >= 1.0
    over.set()
    ticking.join()
    assert ticks[0] > 10, "or it would have stood still from the first of them on"


def test_no_thread_of_pythons_makes_the_call() -> None:
    before = threading.active_count()
    aside = Aside()
    aside.call(Foundation.NSThread, b"sleepForTimeInterval:", 0.01)
    assert threading.active_count() == before


def test_macos_does_not_let_it_doze_while_it_works_and_may_do_so_again_afterwards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held: list[str] = []
    real = Foundation.NSProcessInfo.processInfo()

    class Process:
        def beginActivityWithOptions_reason_(self, how: int, why: str) -> Any:  # noqa: N802
            token = real.beginActivityWithOptions_reason_(how, why)
            held.append(why)
            return token

        def endActivity_(self, token: Any) -> None:  # noqa: N802
            real.endActivity_(token)
            held.pop()

    class Info:
        processInfo = staticmethod(Process)  # noqa: N815

    monkeypatch.setattr(Foundation, "NSProcessInfo", Info)
    with pytest.raises(ValueError), awake():
        assert held == ["The camera is open."]
        raise ValueError
    assert held == []

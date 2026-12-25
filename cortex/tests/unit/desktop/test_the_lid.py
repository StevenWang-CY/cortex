"""Falling asleep, waking and a clock that was set, from a macOS that a test plays."""

from __future__ import annotations

import threading

import pytest

pytest.importorskip("AppKit")

import AppKit
import Foundation

from cortex.apps.desktop_shell.app.lid import Lid
from cortex.libs.schemas.realtime import MacNews
from cortex.tests.support.desktop import application, until

WILL_SLEEP = AppKit.NSWorkspaceWillSleepNotification


class Played:
    """macOS, as far as it says something. Nobody else hears what is said here."""

    def __init__(self) -> None:
        application()
        self.centres = {
            name: Foundation.NSNotificationCenter.alloc().init()
            for name in ("workspace", "this program", "every program")
        }
        self.heard: list[tuple[str, bool, bool]] = []
        """What, whether macOS waits, and whether it came in the thread of the windows."""
        self.lid = Lid(self._hear, centres=self.centres)  # type: ignore[arg-type]

    def _hear(self, news: MacNews, *, waits: bool) -> None:
        self.heard.append((news.what, waits, threading.current_thread() is threading.main_thread()))

    def says(self, centre: str, name: str) -> None:
        self.centres[centre].postNotificationName_object_(name, None)


@pytest.mark.parametrize(("centre", "name", "what", "waits"), [
    ("workspace", WILL_SLEEP, "falls asleep", True),
    ("workspace", AppKit.NSWorkspaceScreensDidSleepNotification, "falls asleep", False),
    ("workspace", AppKit.NSWorkspaceSessionDidResignActiveNotification, "falls asleep", False),
    ("every program", "com.apple.screenIsLocked", "falls asleep", False),
    ("workspace", AppKit.NSWorkspaceScreensDidWakeNotification, "is awake", False),
    ("workspace", AppKit.NSWorkspaceSessionDidBecomeActiveNotification, "is awake", False),
    ("every program", "com.apple.screenIsUnlocked", "is awake", False),
    ("this program", Foundation.NSSystemClockDidChangeNotification, "clock was set", False),
])  # fmt: skip
def test_what_macos_says_means_one_thing_and_is_heard_at_once(
    centre: str, name: str, what: str, waits: bool
) -> None:
    mac = Played()
    mac.says(centre, name)
    assert mac.heard == [(what, waits, True)]


def test_a_mac_that_wakes_by_itself_is_not_awake() -> None:
    """Its screen is off. macOS tells every program all the same."""

    mac = Played()
    mac.says("workspace", AppKit.NSWorkspaceDidWakeNotification)
    assert mac.heard == []


def test_a_clock_may_be_set_while_macos_is_in_another_thread() -> None:
    mac = Played()
    other = threading.Thread(
        target=mac.says, args=("this program", Foundation.NSSystemClockDidChangeNotification)
    )
    other.start()
    other.join()
    until(lambda: mac.heard)
    assert mac.heard == [("clock was set", False, True)]

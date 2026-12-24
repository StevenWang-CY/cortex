"""Without AppKit nothing is done, and everybody hears so."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any, cast

import pytest

from cortex.apps.desktop_shell import mac_native


class Nobody:
    """Stands for a window. Nobody may ask it for its address."""

    def winId(self) -> int:  # noqa: N802
        raise AssertionError("the address of a window that AppKit does not know")


NOBODY = cast(Any, Nobody())


def test_the_probe_of_a_release_has_no_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    assert mac_native.is_macos() == (sys.platform == "darwin")
    monkeypatch.setenv("CORTEX_HEADLESS_STARTUP", "1")
    assert not mac_native.is_macos()
    assert mac_native.appkit() is None
    assert mac_native.objective_c() is None


def test_off_the_screen_no_window_is_touched() -> None:
    """AppKit would take some number for an address, and the program would be gone."""

    assert mac_native.window_of(NOBODY) is None
    assert not mac_native.dress(NOBODY, "#ffffff", dark=False)
    assert not mac_native.float_above(NOBODY)


def test_without_appkit_things_may_move(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mac_native, "appkit", lambda: None)
    assert mac_native.prefers_reduced_motion() is False


@pytest.mark.parametrize(("says", "seen"), [(1 << 1, True), (8194, True), (0, False), (8192, False)])
def test_macos_says_whether_a_window_is_in_sight(
    says: int, seen: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = SimpleNamespace(occlusionState=lambda: says)
    monkeypatch.setattr(mac_native, "window_of", lambda _: window)
    assert mac_native.is_in_sight(NOBODY) is seen


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS tells it")
def test_a_change_of_that_is_heard_until_somebody_has_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    from Foundation import NSNotificationCenter

    def something_changes() -> None:
        centre = NSNotificationCenter.defaultCenter()
        centre.postNotificationName_object_("NSWindowDidChangeOcclusionStateNotification", None)

    monkeypatch.setattr(mac_native, "qt_draws_through_appkit", lambda: True)
    heard: list[str] = []
    enough = mac_native.follow_sight(lambda: heard.append("changed"))
    something_changes()
    enough()
    something_changes()
    assert heard == ["changed"]


def test_where_nobody_can_be_asked_every_window_is_in_sight() -> None:
    assert mac_native.is_in_sight(NOBODY)
    mac_native.follow_sight(lambda: None)()

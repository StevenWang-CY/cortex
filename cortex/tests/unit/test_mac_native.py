"""Without AppKit nothing is done, and everybody hears so."""

from __future__ import annotations

import sys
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

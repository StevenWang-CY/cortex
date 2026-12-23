"""Unit tests for the AppKit bridge.

These tests run on every platform: they stub AppKit imports so non-mac CI
still exercises the public surface, and they verify that the macOS path
no-ops cleanly when the bridge isn't realized.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def _reset_appkit_cache() -> None:
    """Clear the lazy AppKit cache between tests so stubs land cleanly."""
    from cortex.apps.desktop_shell import mac_native

    mac_native._appkit_cache.clear()  # type: ignore[attr-defined]


def test_is_macos_returns_platform_check() -> None:
    from cortex.apps.desktop_shell import mac_native

    assert mac_native.is_macos() == (sys.platform == "darwin")


def test_system_font_constructs_qfont_with_size() -> None:
    """``system_font`` returns a QFont matching the requested size + weight."""
    from cortex.apps.desktop_shell import mac_native

    font = mac_native.system_font(15, "semibold")
    if font is None:  # PySide6 not installed in this environment
        pytest.skip("PySide6 not available")
    assert int(font.pointSizeF()) == 15
    # Apple weight enum: semibold == 600.
    assert int(font.weight()) == 600


def test_without_appkit_it_is_day_and_things_may_move(monkeypatch: pytest.MonkeyPatch) -> None:
    from cortex.apps.desktop_shell import mac_native

    monkeypatch.setattr(mac_native, "is_macos", lambda: False)
    assert mac_native.is_dark_appearance() is False
    assert mac_native.prefers_reduced_motion() is False


def test_apply_vibrancy_no_appkit_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: False,
    )
    from cortex.apps.desktop_shell import mac_native

    class FakeWidget:
        def winId(self) -> int:
            return 0

    assert mac_native.apply_vibrancy(FakeWidget()) is False


def test_apply_unified_titlebar_no_appkit_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: False,
    )
    from cortex.apps.desktop_shell import mac_native

    class FakeWidget:
        def winId(self) -> int:
            return 0

    assert mac_native.apply_unified_titlebar(FakeWidget()) is False


def test_without_appkit_nobody_waits_for_the_system(monkeypatch: pytest.MonkeyPatch) -> None:
    """No observer that would never call, and no class made from a base that is not there."""

    from cortex.apps.desktop_shell import mac_native

    monkeypatch.setattr(mac_native, "is_macos", lambda: False)
    assert mac_native.install_appearance_observer(lambda _dark: None) is None
    assert mac_native._menu_action_target_class() is None


def test_status_bar_item_no_appkit_is_inert(monkeypatch: pytest.MonkeyPatch) -> None:
    """On non-mac builds, ``StatusBarItem`` must construct without raising
    and silently no-op on every method."""
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: False,
    )
    from cortex.apps.desktop_shell import mac_native

    item = mac_native.StatusBarItem()
    item.add_action("Dashboard", lambda: None)
    item.add_separator()
    item.set_state_tint("#D97757")
    item.set_visible(True)
    # No assertions on internal state — the contract is just "doesn't raise".


def test_hex_to_nscolor_returns_none_without_appkit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: False,
    )
    from cortex.apps.desktop_shell import mac_native

    assert mac_native._hex_to_nscolor("#D97757") is None


# ---------------------------------------------------------------------------
# P2-FEAT-SCREENSHARE — screen_share_active()
# ---------------------------------------------------------------------------


def _install_fake_quartz(
    monkeypatch: pytest.MonkeyPatch,
    *,
    ids: tuple[int, ...],
    captured: set[int] = frozenset(),  # type: ignore[assignment]
    mirrored: set[int] = frozenset(),  # type: ignore[assignment]
) -> None:
    quartz = types.ModuleType("Quartz")

    def _get_active(_max: int, _l: Any, _c: Any) -> tuple[int, tuple[int, ...], int]:
        return (0, ids, len(ids))

    quartz.CGGetActiveDisplayList = _get_active  # type: ignore[attr-defined]
    quartz.CGMainDisplayID = lambda: ids[0] if ids else 1  # type: ignore[attr-defined]
    quartz.CGDisplayIsCaptured = lambda d: d in captured  # type: ignore[attr-defined]
    quartz.CGDisplayIsInMirrorSet = lambda d: d in mirrored  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "Quartz", quartz)


def test_screen_share_active_false_off_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: False,
    )
    from cortex.apps.desktop_shell import mac_native

    assert mac_native.screen_share_active() is False


def test_screen_share_active_false_when_no_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: True,
    )
    _install_fake_quartz(monkeypatch, ids=(1, 2))
    from cortex.apps.desktop_shell import mac_native

    assert mac_native.screen_share_active() is False


def test_screen_share_active_true_when_display_captured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: True,
    )
    _install_fake_quartz(monkeypatch, ids=(1, 2), captured={2})
    from cortex.apps.desktop_shell import mac_native

    assert mac_native.screen_share_active() is True


def test_screen_share_active_true_when_mirrored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: True,
    )
    _install_fake_quartz(monkeypatch, ids=(1,), mirrored={1})
    from cortex.apps.desktop_shell import mac_native

    assert mac_native.screen_share_active() is True


def test_screen_share_active_false_when_quartz_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "cortex.apps.desktop_shell.mac_native.is_macos", lambda: True,
    )
    # Force the guarded ``import Quartz`` to fail.
    monkeypatch.setitem(sys.modules, "Quartz", None)
    from cortex.apps.desktop_shell import mac_native

    assert mac_native.screen_share_active() is False

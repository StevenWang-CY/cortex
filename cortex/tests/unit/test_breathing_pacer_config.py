"""The breathing pacer keeps to its pattern, and stands still for whoever wants less motion."""

from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _pyside6_is_mocked() -> bool:
    """test_desktop_shell.py installs lightweight mock PySide6 modules
    that have no ``__file__``. Re-importing real PySide6 segfaults."""
    pyside6 = sys.modules.get("PySide6")
    if pyside6 is None:
        return False
    return getattr(pyside6, "__file__", None) is None


pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(autouse=True)
def _skip_if_pyside6_mocked():
    """Skip when test_desktop_shell.py's mocks override real PySide6."""
    if _pyside6_is_mocked():
        pytest.skip(
            "PySide6 mocked by earlier test in session — run in isolation",
        )


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance() or QApplication([])
    return app


def test_pacer_honours_explicit_pattern_argument(qapp: QApplication) -> None:
    from cortex.apps.desktop_shell.overlay import BreathingPacer

    pacer = BreathingPacer(pattern=(2, 3, 5))
    assert pacer._inhale == 2
    assert pacer._hold == 3
    assert pacer._exhale == 5
    assert pacer._cycle == 10


def test_without_an_argument_it_breathes_as_always(qapp: QApplication) -> None:
    from cortex.apps.desktop_shell.overlay import BreathingPacer

    pacer = BreathingPacer()
    assert (pacer._inhale, pacer._hold, pacer._exhale) == (4, 7, 8)


def test_pacer_phase_math_uses_configured_cadence(qapp: QApplication) -> None:
    """The _get_phase() output must reflect the configured pattern, not
    the legacy 4-7-8 constants."""
    from cortex.apps.desktop_shell.overlay import BreathingPacer

    pacer = BreathingPacer(pattern=(2, 3, 5))
    pacer.start()

    # At elapsed = 0 ms we're at the start of the inhale phase.
    pacer._elapsed_ms = 0
    phase, remaining, scale = pacer._get_phase()
    assert phase == "Inhale"
    assert remaining == pytest.approx(2.0)
    # At elapsed = 2 100 ms (just past inhale boundary), we're in hold.
    pacer._elapsed_ms = 2100
    phase, remaining, _ = pacer._get_phase()
    assert phase == "Hold"
    # At elapsed = 5 100 ms (past inhale + hold), we're in exhale.
    pacer._elapsed_ms = 5100
    phase, remaining, _ = pacer._get_phase()
    assert phase == "Exhale"
    pacer.stop()


def test_pacer_runs_configured_timer_in_ordinary_mode(qapp: QApplication) -> None:
    from cortex.apps.desktop_shell.overlay import BreathingPacer

    pacer = BreathingPacer(pattern=(2, 3, 5))
    try:
        pacer.start(reduced_motion=False)
        assert pacer._reduced_motion is False
        assert pacer._timer.isActive() is True
        assert pacer._display_state() == ("Inhale", "2s", pytest.approx(0.3))
    finally:
        pacer.stop()


def test_pacer_is_static_and_countdown_free_under_reduced_motion(
    qapp: QApplication,
) -> None:
    from cortex.apps.desktop_shell.overlay import BreathingPacer

    pacer = BreathingPacer(pattern=(2, 3, 5))
    pacer.start(reduced_motion=True)
    try:
        assert pacer.is_active is True
        assert pacer._reduced_motion is True
        assert pacer._timer.isActive() is False
        assert pacer._display_state() == ("Breathe", "at your pace", 0.46)

        pacer._tick()
        assert pacer._elapsed_ms == 0
    finally:
        pacer.stop()

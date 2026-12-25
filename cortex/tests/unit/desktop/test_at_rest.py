"""The check that a window is at rest. It stands behind every page, so it is tried itself: on what never
stops, and on what comes only once and just while it looks."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QTimer, QVariantAnimation
from PySide6.QtWidgets import QWidget

from cortex.tests.support import desktop
from cortex.tests.support.desktop import assert_at_rest, passes, shown


def a_window() -> QWidget:
    return shown(QWidget(), width=200, height=100)


def test_a_sign_that_comes_once_is_no_unrest_whenever_it_comes(monkeypatch: pytest.MonkeyPatch) -> None:
    """On a slow Mac it came just while somebody looked, once in some thousand times."""

    quick = desktop.pump

    def slow(turns: int = 4) -> None:
        for _ in range(turns):
            time.sleep(0.002)
            quick(1)

    for left in range(10, 80, 10):
        window = a_window()
        rang: list[int] = []
        late = QTimer(window, singleShot=True, interval=400)
        late.timeout.connect(lambda window=window, rang=rang: (rang.append(1), window.update()))
        late.start(400)
        passes((400 - left) / 1000)
        monkeypatch.setattr(desktop, "pump", slow)
        assert_at_rest(window)
        monkeypatch.setattr(desktop, "pump", quick)
        passes(0.1)
        assert rang == [1], "it is not held up either"


@pytest.mark.parametrize("single", [True, False])
def test_what_starts_itself_again_and_again_is(single: bool) -> None:
    window = a_window()
    again = QTimer(window, singleShot=single, interval=16)
    if single:
        again.timeout.connect(again.start)
    again.start()
    with pytest.raises(AssertionError, match="16 ms"):
        assert_at_rest(window)


def test_a_movement_without_an_end_is_as_well() -> None:
    window = a_window()
    forever = QVariantAnimation(window, startValue=0.0, endValue=1.0, duration=5_000)
    forever.setLoopCount(-1)
    forever.start()
    with pytest.raises(AssertionError, match="movement"):
        assert_at_rest(window)

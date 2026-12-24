"""Whether a window is at rest, measured in time and not in turns of the event loop."""

from __future__ import annotations

import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLineEdit, QWidget

from cortex.tests.support.desktop import Count, counted, pump


def assert_at_rest_for_a_while(window: QWidget, seconds: float = 0.3) -> None:
    """Nobody touches it, so nothing is painted or arranged, and no timer rings again and again.

    What was pressed a moment ago may come to its end first. A text cursor may blink.
    """

    typing = isinstance(window.focusWidget(), QLineEdit)
    end = time.monotonic() + 5
    while _works(_listen(0.1), typing):
        assert time.monotonic() < end, "it never comes to rest"
    count = _listen(seconds)
    assert not _works(count, typing), count.who
    again = [timer for timer in window.findChildren(QTimer) if timer.isActive() and not timer.isSingleShot()]
    assert not again, [(type(timer.parent()).__name__, timer.interval()) for timer in again]


def _listen(seconds: float) -> Count:
    """On a busy Mac so much time may go by in a single turn, and nobody would have heard anything."""

    end, turns = time.monotonic() + seconds, round(seconds / 0.01)
    with counted() as count:
        while turns > 0 or time.monotonic() < end:
            pump(1)
            time.sleep(0.005)
            turns -= 1
    return count


def _works(count: Count, typing: bool) -> bool:
    return bool(count.layouts or not typing and (count.paints or count.timers))

"""The Mac that Cortex runs on, as :class:`cortex.libs.ports.mac.Mac`.

It is asked and never listened to. macOS counts the seconds since the last key and click
and tells them to anybody, so Cortex needs no permission, and no process of it wakes up when
somebody types. Its frameworks are loaded with the first question.
"""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from typing import Any, TypeVar

from cortex.libs.utils.listening import DICTATION, listeners, the_usual_microphone_runs

logger = logging.getLogger(__name__)

T = TypeVar("T")

_ALMOST = 4.0
"""Points. A window that fills a display need not do so to the last one."""


class ThisMac:
    """On another system than macOS nobody is there, and nothing speaks against anything."""

    def since_input(self) -> float | None:
        return self._ask(None, lambda: _seconds_since(_quartz().kCGAnyInputEventType))

    def since_hands(self) -> float | None:
        def ask() -> float:
            quartz = _quartz()
            return min(
                _seconds_since(kind)
                for kind in (
                    quartz.kCGEventKeyDown,
                    quartz.kCGEventLeftMouseDown,
                    quartz.kCGEventRightMouseDown,
                    quartz.kCGEventOtherMouseDown,
                    quartz.kCGEventScrollWheel,
                )
            )

        return self._ask(None, ask)

    def in_use(self) -> bool:
        def ask() -> bool:
            quartz = _quartz()
            session = quartz.CGSessionCopyCurrentDictionary()
            return (
                session is not None
                and bool(session.get("kCGSSessionOnConsoleKey", True))
                and not session.get("CGSSessionScreenIsLocked", False)
                and not quartz.CGDisplayIsAsleep(quartz.CGMainDisplayID())
            )

        return self._ask(False, ask)

    def in_front(self) -> str:
        def ask() -> str:
            from AppKit import NSWorkspace

            _turn_the_run_loop()
            program = NSWorkspace.sharedWorkspace().frontmostApplication()
            return str(program.bundleIdentifier() or "") if program is not None else ""

        return self._ask("", ask)

    def microphone_in_use(self) -> bool:
        return self._ask(False, _on_a_call)

    def others_see_it(self) -> bool:
        def ask() -> bool:
            quartz = _quartz()
            return any(
                quartz.CGDisplayIsInMirrorSet(display) or quartz.CGDisplayIsCaptured(display)
                for display in _displays()
            )

        return self._ask(False, ask)

    def is_covered(self) -> bool:
        return self._ask(False, _is_covered)

    @staticmethod
    def _ask(otherwise: T, question: Callable[[], T]) -> T:
        """What macOS answers, or ``otherwise`` if it has no answer to this."""

        if sys.platform != "darwin":
            return otherwise
        try:
            return question()
        except Exception:
            logger.debug("macOS has no answer", exc_info=True)
            return otherwise


def _quartz() -> Any:
    import Quartz

    return Quartz


def _seconds_since(kind: int) -> float:
    """Of the hardware only. What a program types is not somebody."""

    quartz = _quartz()
    state = quartz.kCGEventSourceStateHIDSystemState
    return float(quartz.CGEventSourceSecondsSinceLastEventType(state, kind))


def _turn_the_run_loop() -> None:
    """Without this the program in front stays the one that it was at the first question.

    macOS brings such news to the run loop of the main thread. In the app the window turns
    it. In a daemon without one nobody does, and there the main thread is the one that asks.
    """

    if threading.current_thread() is threading.main_thread():
        from CoreFoundation import CFRunLoopRunInMode, kCFRunLoopDefaultMode

        CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0, True)


def _displays() -> tuple[int, ...]:
    failed, displays, _ = _quartz().CGGetActiveDisplayList(16, None, None)
    return () if failed else tuple(displays)


def _is_covered() -> bool:
    quartz = _quartz()
    windows = quartz.CGWindowListCopyWindowInfo(
        quartz.kCGWindowListOptionOnScreenOnly | quartz.kCGWindowListExcludeDesktopElements,
        quartz.kCGNullWindowID,
    )
    # Those from the menu bar, the Dock and overlays lie on other layers.
    front = next((w for w in windows or () if w.get(quartz.kCGWindowLayer, 0) == 0), None)
    if front is None:
        return False
    box = front[quartz.kCGWindowBounds]
    window = tuple(float(box[side]) for side in ("X", "Y", "Width", "Height"))
    return any(
        all(abs(one - other) < _ALMOST for one, other in zip(window, screen, strict=True))
        for screen in map(_bounds, _displays())
    )


def _bounds(display: int) -> tuple[float, float, float, float]:
    box = _quartz().CGDisplayBounds(display)
    return box.origin.x, box.origin.y, box.size.width, box.size.height


def _on_a_call() -> bool:
    """Some program listens to a microphone. Dictation does not count, because whoever talks to
    their own Mac is alone with it."""

    who = listeners()
    if who is None:
        return bool(the_usual_microphone_runs())
    return any(not name.startswith(DICTATION) for name in who)


__all__ = ["ThisMac"]

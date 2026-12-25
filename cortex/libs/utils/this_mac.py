"""The Mac that Cortex runs on, as :class:`cortex.libs.ports.mac.Mac`.

It is asked and never listened to. macOS counts the seconds since the last key and click
and tells them to anybody, so Cortex needs no permission, and no process of it wakes up when
somebody types. Its frameworks are loaded with the first question.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import Any, TypeVar

from cortex.libs.ports.mac import Opens
from cortex.libs.utils.listening import DICTATION, listeners, the_usual_microphone_runs
from cortex.libs.utils.opening import what_it_opens

logger = logging.getLogger(__name__)

T = TypeVar("T")

_ALMOST = 4.0
"""Points. A window that fills a display need not do so to the last one."""
_AWAKE = ("PreventUserIdleDisplaySleep", "NoDisplaySleepAssertion")
"""What a program asks for that wants the display to stay awake. The second is its older name."""
_SAFARI, _WEBKIT = "com.apple.Safari", "/WebKit.framework/"
"""Safari has its pages shown by processes that lie outside of it, and one of them may be who asks."""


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
            program = _the_one_in_front()
            return str(program.bundleIdentifier() or "") if program is not None else ""

        return self._ask("", ask)

    def listeners(self) -> frozenset[str] | None:
        nobody: frozenset[str] | None = frozenset()
        return self._ask(nobody, _who_listens)

    def something_plays(self) -> bool:
        return self._ask(False, _display_is_kept_awake)

    def front_plays(self) -> bool:
        def ask() -> bool:
            program = _the_one_in_front()
            if program is None or (own := program.processIdentifier()) == os.getpid():
                return False
            home = program.bundleURL()
            inside = None if home is None else f"{home.path()}/"
            is_safari = str(program.bundleIdentifier() or "").startswith(_SAFARI)

            def is_of_it(process: int) -> bool:
                runs = "" if process == own else _runs(process)
                return (
                    process == own or (inside is not None and runs.startswith(inside))
                    or (is_safari and _WEBKIT in runs)
                )  # fmt: skip

            return any(map(is_of_it, _who_keeps_the_display_awake()))

        return self._ask(False, ask)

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

    def about(self, program: str) -> tuple[str, Opens]:
        def ask() -> tuple[str, Opens]:
            from AppKit import NSRunningApplication

            runs = NSRunningApplication.runningApplicationsWithBundleIdentifier_(program)[0]
            return str(runs.localizedName() or ""), what_it_opens(Path(runs.bundleURL().path()))

        nothing: tuple[str, Opens] = ("", "neither")
        return self._ask(nothing, ask)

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


def _the_one_in_front() -> Any:
    from AppKit import NSWorkspace

    _turn_the_run_loop()
    return NSWorkspace.sharedWorkspace().frontmostApplication()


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


def _display_is_kept_awake() -> bool:
    """Whoever shows a film or slides asks macOS for that. Music asks only that the Mac stays
    awake, and that is another thing."""

    with _about_the_power("IOPMCopyAssertionsStatus") as kinds:
        return bool(kinds.get(_AWAKE[0]))


def _who_keeps_the_display_awake() -> list[int]:
    """The numbers of the processes that have asked for it."""

    with _about_the_power("IOPMCopyAssertionsByProcess") as processes:
        return [
            int(process)
            for process, wishes in processes.items()
            if any(
                wish.get("AssertLevel")
                and (wish.get("AssertionTrueType") in _AWAKE or wish.get("AssertType") in _AWAKE)
                for wish in wishes
            )
        ]


@contextmanager
def _about_the_power(question: str) -> Iterator[Any]:
    """The dictionary with which macOS answers, or an empty one."""

    import objc

    found = ctypes.c_void_p()
    if getattr(_framework("IOKit"), question)(ctypes.byref(found)) or not found.value:
        yield {}
        return
    try:
        yield objc.objc_object(c_void_p=found.value)
    finally:
        # It is a copy, and belongs to whoever has asked.
        _framework("CoreFoundation").CFRelease(found)


def _runs(process: int) -> str:
    """The file that this process runs, or nothing if nobody can tell."""

    room = ctypes.create_string_buffer(4096)
    long = ctypes.CDLL("/usr/lib/libSystem.B.dylib").proc_pidpath(process, room, len(room))
    return os.fsdecode(room.raw[:long]) if long > 0 else ""


@cache
def _framework(name: str) -> ctypes.CDLL:
    """For what has no binding."""

    return ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")


def _who_listens() -> frozenset[str] | None:
    """Dictation does not count: whoever talks to their own Mac is alone with it."""

    who = listeners()
    if who is None:
        return None if the_usual_microphone_runs() else frozenset()
    return frozenset(name for name in who if not name.startswith(DICTATION))


__all__ = ["ThisMac"]

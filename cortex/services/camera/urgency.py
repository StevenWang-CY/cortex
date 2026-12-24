"""How the work gets along with macOS, with the battery and with the rest of the program.

macOS runs a thread of class ``background`` on the cores that take a quarter of the energy.
But on a busy Mac such a thread gets no time for seconds, and one of class ``utility`` not
always either. If it holds Python's lock just then, the whole program stands still with it:
its answers, and its windows. So nothing of Python is less urgent here than the rest of the
program. What takes nearly all of the energy are the calls into macOS, and those are made
:class:`Aside`.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

UTILITY, BACKGROUND = 0x11, 0x09
"""macOS's numbers for work that somebody wants done, and for work that nobody waits for."""

AT_FIRST = 3.0
"""Seconds from the beginning for which calls are made at the pace of ``utility``: somebody
waits for the first answer."""
LATE = 0.1
"""Seconds. On a Mac that has time a call takes a tenth of that, or a fifth."""


class Aside:
    """Has methods of macOS called on a thread that knows nothing of Python.

    It is of class ``background``. If it gets no time, only the one who has asked waits. Then
    this Mac is busy, and all the calls after that one are made faster.
    """

    def __init__(self) -> None:
        import Foundation

        self._macos = Foundation
        self._queue = Foundation.NSOperationQueue.alloc().init()
        self._first_until = time.monotonic() + AT_FIRST
        self._is_busy = False

    def call(self, whom: Any, method: bytes, *what: Any) -> None:
        """Call this method and wait until it is through.

        What is handed over has to be macOS's own. A list of Python's would need Python there.
        """

        begun = time.monotonic()
        faster = self._is_busy or begun < self._first_until
        call = self._macos.NSInvocation.invocationWithMethodSignature_(
            whom.methodSignatureForSelector_(method)
        )
        call.setTarget_(whom)
        call.setSelector_(method)
        for place, each in enumerate(what, 2):
            call.setArgument_atIndex_(each, place)
        call.retainArguments()
        work = self._macos.NSInvocationOperation.alloc().initWithInvocation_(call)
        work.setQualityOfService_(UTILITY if faster else BACKGROUND)
        self._queue.addOperation_(work)
        work.waitUntilFinished()
        if not faster and time.monotonic() - begun > LATE:
            self._is_busy = True


@contextmanager
def awake() -> Iterator[None]:
    """macOS lets a program doze whose windows are closed, and then its clocks run late. This
    keeps it from that. The Mac itself may go to sleep as always."""

    if sys.platform != "darwin":
        yield
        return
    import Foundation

    process = Foundation.NSProcessInfo.processInfo()
    how = Foundation.NSActivityUserInitiatedAllowingIdleSystemSleep
    held = process.beginActivityWithOptions_reason_(how, "The camera is open.")
    try:
        yield
    finally:
        process.endActivity_(held)

"""Work that takes a while, done where no window waits for it."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from itertools import count
from typing import Any, Final, TypeVar

import shiboken6
from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)

T = TypeVar("T")

_A_MOMENT: Final = 1.0


class Errands(QObject):
    """Sends somebody off, and hands the answer over in the window's own thread.

    When the app quits, or whoever asked is gone, the answer is dropped. Of the work itself, the
    end waits only for what was begun a moment ago. What must not be lost half-way does not belong
    here.
    """

    _back = Signal(int, bool, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._numbers = count()
        self._asked: dict[int, tuple[QObject, Callable[[Any], None], Callable[[Exception], None]]] = {}
        """Who wants to know. It stays here: Qt's things must not be let go of in another thread."""
        self._under_way: dict[int, tuple[float, threading.Thread]] = {}
        # From another thread Qt delivers this in ours, one after the other.
        self._back.connect(self._receive)

    def run(
        self, asker: QObject, work: Callable[[], T], then: Callable[[T], None],
        failed: Callable[[Exception], None],
    ) -> None:
        """``work`` in a thread of its own, then exactly one of the other two in this one.

        Neither, if ``asker`` is gone by then.
        """

        number = next(self._numbers)
        self._asked[number] = asker, then, failed
        thread = threading.Thread(target=self._go, args=(number, work), name="cortex-errand", daemon=True)
        self._under_way[number] = time.monotonic(), thread
        thread.start()

    def finish(self) -> None:
        """The app is about to quit. What somebody has pressed right before that is still done, if a
        second is enough."""

        for begun, thread in self._under_way.values():
            thread.join(max(0.0, begun + _A_MOMENT - time.monotonic()))

    def _go(self, number: int, work: Callable[[], object]) -> None:
        try:
            answer: tuple[bool, object] = True, work()
        except Exception as error:
            answer = False, error
        try:
            self._back.emit(number, *answer)
        except RuntimeError:
            logger.debug("Whoever has sent them off is gone")

    def _receive(self, number: int, well: bool, what: Any) -> None:
        del self._under_way[number]
        asker, then, failed = self._asked.pop(number)
        if shiboken6.isValid(asker):
            (then if well else failed)(what)


__all__ = ["Errands"]

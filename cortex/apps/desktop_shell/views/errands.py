"""Work that takes a while, done where no window waits for it."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from itertools import count
from typing import Any, TypeVar

import shiboken6
from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)

T = TypeVar("T")


class Errands(QObject):
    """Sends somebody off, and hands the answer over in the window's own thread.

    Nobody waits for them at the end: when the app quits, or whoever asked is gone, the
    answer is dropped. What must not be lost half-way does not belong here.
    """

    _back = Signal(int, bool, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._numbers = count()
        self._asked: dict[int, tuple[QObject, Callable[[Any], None], Callable[[Exception], None]]] = {}
        """Who wants to know. It stays here: Qt's things must not be let go of in another thread."""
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
        threading.Thread(
            target=self._go, args=(number, work), name="cortex-errand", daemon=True
        ).start()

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
        asker, then, failed = self._asked.pop(number)
        if shiboken6.isValid(asker):
            (then if well else failed)(what)


__all__ = ["Errands"]

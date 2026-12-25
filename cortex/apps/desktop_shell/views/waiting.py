"""Waiting for an answer that may take a moment, or never come."""

from __future__ import annotations

from typing import Final, Literal

from PySide6.QtCore import QObject, QTimer, Signal

from cortex.apps.desktop_shell.theme import motion

Stage = Literal["", "asked", "long", "lost"]


class Waiting(QObject):
    """From a question, or from a press, to its answer.

    ``slow`` says that somebody has begun to notice the wait. ``lost`` says that nobody is
    going to answer, and that it can be asked again.
    """

    SLOW_MS: Final = motion.SLOW_MS
    LOST_MS: Final = 5_000

    slow = Signal()
    lost = Signal()

    def __init__(self, parent: QObject, *, lost_ms: int = 0) -> None:
        """``lost_ms`` for something that takes longer than others."""

        super().__init__(parent)
        self.stage: Stage = ""
        """Nobody waits; somebody does and has not noticed; has noticed; has waited in vain."""
        self._stood: object = None
        self._slow = QTimer(self, singleShot=True, interval=self.SLOW_MS)
        self._slow.timeout.connect(self.notice)
        self._lost = QTimer(self, singleShot=True, interval=lost_ms or self.LOST_MS)
        self._lost.timeout.connect(self.give_up)

    @property
    def on(self) -> bool:
        return self.stage in ("asked", "long")

    def begin(self, stands: object = None) -> None:
        """``stands`` is how it is now, if the answer is a document in which that has changed."""

        self.stage, self._stood = "asked", stands
        self._slow.start()
        self._lost.start()

    def notice(self) -> None:
        """It has become a wait. Whoever has pressed "Try again" knows that from the beginning."""

        if self.stage == "asked":
            self.stage = "long"
            self._slow.stop()
            self.slow.emit()

    def give_up(self) -> None:
        """Nobody is going to answer."""

        if self.on:
            self._stop("lost")
            self.lost.emit()

    def hear(self, stands: object) -> None:
        """How it is in the latest document. Many of them are about something else."""

        if stands != self._stood:
            self.end()

    def end(self) -> None:
        """The answer is there, or nobody wants it any more."""

        self._stop("")

    def _stop(self, stage: Stage) -> None:
        self.stage = stage
        self._slow.stop()
        self._lost.stop()


__all__ = ["Stage", "Waiting"]

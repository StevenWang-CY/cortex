"""Whether this is a good moment to say something.

Nobody is spoken to in the middle of a line. Once their hands have rested for ten seconds they are
not in one any more: after that the next key is half as likely to come at once as at any other time.

What is about the task itself, an error or a failed attempt, may come a little sooner, when a step
is over: they have saved, a run or a test has ended, a verdict has come, and they have done nothing
since. There is no other rule, and nothing is said because it has waited for long.
"""

from __future__ import annotations

from typing import Literal

from cortex.application.clock import Clock

AT_REST = 10.0
"""Seconds without a key, a click or a word that something listens to."""
SETTLED = 2.0
"""The same after a step. Whoever goes on at once is in the middle of the next one."""

Good = Literal["a step was over", "hands at rest"]
"""What makes a moment a good one."""


class Moment:
    """Told when a step of the task is over, and asked whether now is a good time."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._step: float | None = None
        self.failed: float | None = None
        """When something that they had started has failed last, a test for example. In seconds of
        the clock that nobody sets."""

    def step(self, *, failed: bool = False) -> None:
        """They have saved, or something has run or was judged."""

        self._step = self._now()
        if failed:
            self.failed = self._step

    def good(self, *, hands: float, the_task: bool) -> Good | None:
        """Why something should be said now, or ``None`` if it should not. ``hands`` are the seconds
        since they did something last, and ``the_task`` says that it is about what they are at."""

        if hands >= AT_REST:
            return "hands at rest"
        if the_task and self._step is not None and hands >= max(SETTLED, self._now() - self._step):
            return "a step was over"
        return None

    def forget(self) -> None:
        self._step = self.failed = None

    def _now(self) -> float:
        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["AT_REST", "SETTLED", "Good", "Moment"]

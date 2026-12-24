"""Whether this is the moment to say something that can wait a little.

Two kinds of things are said, and each has its own good moment.

What is about the task itself, an error or a failed attempt, helps while they are still in
the middle of it, and disturbs in the middle of a line. So it is said when a step is over:
they saved, a run or a test ended, a verdict came. Or when their hands have come to rest,
because then they are thinking about it.

Everything else, a break or the way back from somewhere, waits until they have finished
with something: another program or page comes to the front after they had stayed with the
last one, they are back, a call has ended. To and fro between two windows is none of it.

If nothing of the kind happens, it is said after a while all the same.
"""

from __future__ import annotations

from typing import Literal

STAYED = 30.0
"""Seconds with one thing in front, and leaving it means that something is finished."""
WARM = 10.0
"""Seconds for which a moment lasts."""
SETTLED = 2.0
"""Seconds without a key. Whoever has begun to type is in the middle of the next thing."""
AT_REST = 10.0
"""Seconds without a key, and they are not in the middle of a line any more. After that,
the next one is half as likely to come at once as at any other time."""
PATIENCE = 4 * 60.0
"""So long it waits."""
HURRY = 90.0
"""The same if they said that it is hard going."""

About = Literal["the task", "the rest"]
Good = Literal["a step was over", "hands at rest", "something was finished", "waited long enough"]
"""What makes a moment a good one."""


class Moment:
    """Told what comes to the front and what is over, and asked whether now is a good time.

    All times are seconds on one clock that goes on during sleep.
    """

    def __init__(self) -> None:
        self._front: tuple[str, float] | None = None
        self._finished: float | None = None
        self._step: float | None = None

    def in_front(self, what: str, at: float) -> None:
        """This program or page has the keyboard now. May be told again and again."""

        if self._front is not None and self._front[0] == what:
            return
        if self._front is not None and at - self._front[1] >= STAYED:
            self.finished(at)
        self._front = what, at

    def finished(self, at: float) -> None:
        """Something is over that had nothing to do with the task: a call, a break."""

        self._finished = at

    def step(self, at: float) -> None:
        """A step of the task is over: something was saved, has run, or was judged."""

        self._step = at

    def good(
        self, at: float, about: About, *, waits_since: float, hands: float, hard: bool = False
    ) -> Good | None:
        """Why something that ``waits_since`` then should be said now, or ``None`` if it should
        not.

        ``hands`` are the seconds since the last key or click, and ``hard`` says that they called
        it hard going themselves.
        """

        if hands < SETTLED:
            return None
        if about == "the task" and _just(self._step, at):
            return "a step was over"
        if about == "the task" and hands >= AT_REST:
            return "hands at rest"
        if about == "the rest" and _just(self._finished, at):
            return "something was finished"
        long = at - waits_since >= (HURRY if hard else PATIENCE)
        return "waited long enough" if long else None


def _just(moment: float | None, at: float) -> bool:
    return moment is not None and 0 <= at - moment <= WARM

"""What somebody's own answers have taught, and what follows from it for the present half hour.

The answers and what was measured before each of them are gone through from the first one, whenever
there is another (:mod:`~.learner`). They come from the rows that are kept of each day, so a day that is
erased is not learned from any more, and nothing else is written down.

It says nothing until it has proven itself: until it would have been right about their last answers
more often than whoever only knows how often they give each of them, and what they said last. It falls
silent again when that is no longer so. For most people it stays silent, and the page says that too, and
whether the camera has brought anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal, Protocol

from cortex.application.clock import Clock
from cortex.services.watching.halves import HALF_HOUR_MS, Halves, Numbers

if TYPE_CHECKING:
    from cortex.services.watching.learner import Learned

logger = logging.getLogger(__name__)

LEAST: Final = 20
"""So many answers have to be there before anything is worked out. The learner says nothing before
that either, and until then numpy need not be loaded."""
ENOUGH_FOR_THE_CAMERA: Final = 200
"""So many answers with an open camera, and if that has not helped by then, hardly anybody would notice
that it does. A camera that is worth something is found out within so many by nine in ten."""
MOST: Final = 1_000
"""Nobody gives so many in half a year who is asked five times a day at most."""
DAY_MS: Final = 48 * HALF_HOUR_MS
KEPT_MS, STEP_MS = 180 * DAY_MS, 30 * DAY_MS
"""It begins with the first answer of a month and not with the oldest that is kept. That one goes with
every day, and what is shown would come and go with it."""
LONGEST_MS: Final = 4 * HALF_HOUR_MS
"""What they say of a longer time is not about its last half hour."""
AGAIN_MS: Final = 5 * 60_000
"""So often it is asked how the present half hour looks."""
_ANSWERS: Final = {"easy": 0, "usual": 1, "hard": 2}

Camera = Literal["", "too early", "helps", "adds nothing"]
Said = tuple[int, int, str, int]
"""From, until, the word, and when it was said."""


class Words(Protocol):
    def said(self, start_ms: int, end_ms: int) -> Sequence[Said]: ...


@dataclass(frozen=True, slots=True)
class Taught:
    """How it stands. The numbers are about the last answers."""

    told: int = 0
    """So many answers there are in all."""
    open: bool = False
    """It has proven itself, and may be shown."""
    of: int = 0
    right: int = 0
    """Of so many it would have been right about so many,"""
    simple: int = 0
    """and the better of two simple ways about so many."""
    camera: Camera = ""
    """Whether what the camera sees has made it better. Empty: it was hardly ever open."""


class Learning:
    """``words`` are the rows of what they have said, and ``changed`` is called when the page has
    something else to say."""

    def __init__(
        self, clock: Clock, words: Words, halves: Halves, *, changed: Callable[[], None]
    ) -> None:
        self._clock = clock
        self._words = words
        self._halves = halves
        self._changed = changed
        self._numbers: dict[Said, Numbers | None] = {}
        """What was measured before each answer. It does not change any more, but it can be erased."""
        self._made_of: tuple[Said, ...] = ()
        self._learned: Learned | None = None
        self._asked_at = 0
        self._hard_since: int | None = None
        self.taught = Taught()

    @property
    def hard_since(self) -> int | None:
        """Since when it looks like hard going, in Unix milliseconds. ``None`` if it does not, or if
        that cannot be told."""

        return self._hard_since

    async def look(self) -> None:
        """Comes with every look at somebody who is there."""

        said = self._answers()
        if said != self._made_of:
            await self._learn(said)
        now = self._clock.unix_ms()
        if self._learned is not None and not 0 <= now - self._asked_at < AGAIN_MS:
            self._asked_at = now
            await self._ask(now)

    def forget(self) -> None:
        """Something was erased. What is left is gone through anew with the next look."""

        self._numbers.clear()
        self._made_of, self._learned, self._hard_since = (), None, None
        self.taught = Taught()

    # -- inside ------------------------------------------------------------

    def _answers(self) -> tuple[Said, ...]:
        """In the order of the time that they are about. Of two about the same time the later one is
        what they mean."""

        latest: dict[int, Said] = {}
        now = self._clock.unix_ms()
        for row in self._words.said(-((KEPT_MS - now) // STEP_MS) * STEP_MS, now + HALF_HOUR_MS):
            start, end, word, at = row
            if word not in _ANSWERS or end - start > LONGEST_MS:
                continue
            before = latest.get(end)
            if before is None or at >= before[3]:
                latest[end] = row
        return tuple(latest[end] for end in sorted(latest))[-MOST:]

    async def _learn(self, said: tuple[Said, ...]) -> None:
        cases = []
        for place, row in enumerate(said):
            if row in self._numbers:
                numbers = self._numbers[row]
            else:
                numbers = self._numbers[row] = self._halves.before(row[1])
                if place % 50 == 49:
                    await asyncio.sleep(0)
            if numbers is not None:
                cases.append((row[1], _ANSWERS[row[2]], numbers))
        learned = None if len(cases) < LEAST else await asyncio.to_thread(_learn, cases)
        if said != self._answers():
            return  # Something was said or erased meanwhile. The next look begins again.
        self._made_of, self._learned, self._asked_at = said, learned, 0
        if learned is None:
            self._stand(Taught(told=len(cases)), None)
            return
        proof = learned.proof
        self._stand(
            Taught(
                proof.told, proof.open, proof.answers, proof.right, proof.baseline, _camera(learned)
            ),
            self._hard_since,
        )

    async def _ask(self, now: int) -> None:
        """How the half hour looks that ends now."""

        learned, numbers = self._learned, self._halves.before(now)
        assert learned is not None
        chances = None
        if learned.proof.open and numbers is not None:
            chances = await asyncio.to_thread(learned.expects, now, numbers)
        if learned is self._learned:
            hard = chances is not None and max(chances) == chances[2]
            self._stand(self.taught, (self._hard_since or now) if hard else None)

    def _stand(self, taught: Taught, hard_since: int | None) -> None:
        if (taught, hard_since) != (self.taught, self._hard_since):
            self.taught, self._hard_since = taught, hard_since
            self._changed()


def _camera(learned: Learned) -> Camera:
    camera = learned.camera
    if camera is None:
        return ""
    if camera.open and learned.proof.open:
        return "helps"
    return "too early" if camera.told < ENOUGH_FOR_THE_CAMERA else "adds nothing"


def _learn(cases: Sequence[tuple[int, int, Numbers]]) -> Learned:
    """In a thread. It loads numpy, and takes a tenth of a second for five hundred answers."""

    from cortex.services.watching.learner import Case, learn

    return learn([Case(at, answer, numbers) for at, answer, numbers in cases])


__all__ = ["LEAST", "Learning", "Taught"]

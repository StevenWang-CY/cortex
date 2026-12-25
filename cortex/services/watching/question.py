"""When somebody is asked how the last half hour was, if they have switched that on.

Nothing but their own word can say it. What is learned from their answers is worth as much as the hours
are different that they are about. So it is not asked when something seems to be hard, but when enough
time has gone by since the last question, and not each time after the same: an hour and a quarter at
the least, up to twice as much, and five times a day at the most.

It is a small window that takes no keyboard and goes by itself. Whoever lets it go three times in a row
is asked once a day until they answer again. It keeps out of the way of everything else: of a card, a
quiet hour, a call, others who see the screen, and of hands that are at work.
"""

from __future__ import annotations

import logging
import random
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import astuple, dataclass
from typing import Any, Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.store import Store
from cortex.libs.schemas.views import QuestionView, SaidAct
from cortex.services.keeping.record import Record
from cortex.services.presentation.focus import ANSWERS, HALF_HOUR_MS
from cortex.services.presentation.words import MINUTE_MS
from cortex.services.suggesting.moment import AT_REST
from cortex.storage.key_value_store import ASKED

logger = logging.getLogger(__name__)

APART_MS = 75 * MINUTE_MS
"""From one question to the next at least, and at most twice as long."""
A_DAY = 5
IN_VAIN = 3
"""After so many without an answer it is asked once a day."""
WORKED_MS = 20 * MINUTE_MS
"""So much of the half hour they have worked, or there is nothing to ask. And so much lies between it
and the end of a film."""
STAYS_MS, HELD_MS = 45_000, 60_000
"""The window goes by itself after so long, and if somebody has the pointer on it, after so much
more."""
_KEPT = 20
_FOR = "Cortex learns from your answers what a hard half hour looks like for you."


def ask(now: int, *, first: bool, rev: int) -> QuestionView:
    """About the half hour that ends now. ``first``: they have never been asked before."""

    return QuestionView(
        rev=rev, id=f"how-{now}", title="How was the last half hour?", text=_FOR if first else "",
        answers=ANSWERS, start=now - HALF_HOUR_MS, end=now, ends=now + STAYS_MS,
    )


class Gate(Protocol):
    def closed(self) -> object | None:
        """Why nobody may be spoken to now, or ``None``."""

    def is_shown(self) -> None:
        """Something is said, and the next is not to come as soon as that is over."""


@dataclass(slots=True)
class Asked:
    at: int
    """Unix milliseconds."""
    answered: bool = False


class Question:
    """``worked`` says how much of the time since some moment they have worked, in milliseconds, and
    ``began`` when their day began. ``busy`` says that there is a card, or that they listen to a
    lecture, and ``watches`` that they may watch a film: nobody has to say how that was. ``hands`` are
    the seconds since they did or said something last. ``say`` tells the window. ``dice`` draws a number
    from 0 to 1."""

    def __init__(
        self,
        store: Store,
        clock: Clock,
        *,
        wanted: Callable[[], bool],
        worked: Callable[[int], int],
        began: Callable[[], int],
        gate: Gate,
        busy: Callable[[], bool],
        watches: Callable[[], bool],
        hands: Callable[[], float],
        say: Callable[[QuestionView], None],
        dice: Callable[[], float] = random.random,
    ) -> None:
        self._clock = clock
        self._wanted = wanted
        self._worked = worked
        self._began = began
        self._gate = gate
        self._busy = busy
        self._watches = watches
        self._hands = hands
        self._say = say
        self._dice = dice
        self._record = Record(store, ASKED, self._to_json)
        self._asked: list[Asked] = []
        self._not_before = 0
        self._film_at = 0
        """When they were found to watch one last. Unix milliseconds, like the others."""
        self._rev = 0
        self.now: QuestionView | None = None
        """The one that is on the screen."""

    async def load(self) -> None:
        kept = await self._record.read()
        self._asked = [Asked(*one) for one in kept.get("asked", ())]
        self._not_before = kept.get("not_before", 0)

    # -- with every look ---------------------------------------------------

    async def look(self) -> None:
        """Ask, if it is time. Put the question away, if its own is over or something is in the way."""

        now, wanted = self._clock.unix_ms(), self._wanted()
        if watches := wanted and self._watches():
            self._film_at = now
        if self.now is not None:
            over = not self.now.end <= now < (self.now.ends or 0) + HELD_MS
            if over or watches or self._busy() or not wanted:
                self._put_away()
            return
        if not self._is_due(now) or self._hands() < AT_REST or self._is_in_the_way():
            return
        if self._worked(now - HALF_HOUR_MS) < WORKED_MS or 0 <= now - self._film_at < WORKED_MS:
            return
        first, before = not self._asked, self._not_before
        self._asked = [*self._asked[1 - _KEPT :], asked := Asked(now)]
        self._not_before = now + APART_MS + round(self._dice() * APART_MS)
        await self._record.write()
        if not self._wanted() or self._is_in_the_way() or asked not in self._asked:
            # Somebody has pressed Pause meanwhile, or has everything erased, or others look on. So
            # nobody was asked.
            self._asked = [one for one in self._asked if one is not asked]
            self._not_before = before
            await self._record.write()
            return
        self._gate.is_shown()
        self._tell(ask(now, first=first, rev=self._next()))

    async def heard(self, act: SaidAct) -> None:
        """They have said how some time was. If it was the one that was asked about, that is the
        answer, also a little after the window has gone. If they have said it by themselves, nobody has
        to ask for a while."""

        now = self._clock.unix_ms()
        if act.take_back or act.word == "not one thing":
            return
        if act.start is None:
            self._not_before = max(self._not_before, now + APART_MS)
        if self._asked and act.end == self._asked[-1].at:
            self._asked[-1].answered = True
        await self._record.write()
        self._put_away()

    def stop(self) -> None:
        """It is quiet from now on, or others look on."""

        self._put_away()

    # -- forgetting --------------------------------------------------------

    @asynccontextmanager
    async def forget(self) -> AsyncIterator[None]:
        async with self._record.held():
            yield
            self._asked.clear()
            self._put_away()

    async def forget_between(self, first: int, until: int) -> None:
        self._asked = [asked for asked in self._asked if not first <= asked.at < until]
        await self._record.surely()

    # -- inside ------------------------------------------------------------

    def _is_in_the_way(self) -> bool:
        """There is a card or a film, or nobody may be spoken to now."""

        return self._busy() or self._watches() or self._gate.closed() is not None

    def _is_due(self, now: int) -> bool:
        if not self._wanted():
            return False
        if self._not_before - now > 2 * APART_MS:
            self._not_before = now  # Somebody has set the clock back.
        if now < self._not_before:
            return False
        today = [asked for asked in self._asked if asked.at >= self._began()]
        last = self._asked[-IN_VAIN:]
        in_vain = len(last) == IN_VAIN and not any(asked.answered for asked in last)
        return len(today) < (1 if in_vain else A_DAY)

    def _put_away(self) -> None:
        if self.now is not None:
            self._tell(QuestionView(rev=self._next(), id=""))

    def _tell(self, view: QuestionView) -> None:
        self.now = view if view.id else None
        self._say(view)

    def _next(self) -> int:
        self._rev = max(self._rev + 1, self._clock.unix_ms())
        return self._rev

    def _to_json(self) -> dict[str, Any]:
        return {"asked": [astuple(asked) for asked in self._asked], "not_before": self._not_before}


__all__ = ["APART_MS", "A_DAY", "HELD_MS", "IN_VAIN", "STAYS_MS", "Question", "ask"]

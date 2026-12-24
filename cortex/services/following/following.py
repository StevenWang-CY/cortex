"""What somebody is with, told to the estimate as it happens.

It is asked for together with the looks of :mod:`cortex.services.suggesting.suggestions` and has no
timer of its own. Between two looks the browsers and the editors say by themselves what comes to
their front. The same news tell :mod:`~cortex.services.suggesting.moment` when somebody has
finished with something. That goes on when the estimate is switched off, and stops in a pause.

Whatever is told here is kept as a digest and as stretches of time, on this Mac alone.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.clients import Client
from cortex.libs.ports.store import Store
from cortex.libs.schemas.context import InFront
from cortex.libs.schemas.views import SaidAct
from cortex.services.context_engine.known import name_of, what_is, who_answers
from cortex.services.estimate import Estimate, FailedAttempts, Piece, Rows, Said, SameError, words
from cortex.services.estimate.fronts import ABSENCE
from cortex.services.estimate.hard import HOLDS_MS, their_word
from cortex.services.following.in_front import (
    SOMETHING,
    With,
    a_file,
    a_page,
    a_program,
    passes_by,
)
from cortex.services.following.names import Names
from cortex.services.following.places import Places
from cortex.services.keeping.today import Measured
from cortex.services.noticing import Going, HardGoing, Look
from cortex.services.presentation.facts import Reading, Stretch
from cortex.services.suggesting.moment import Moment
from cortex.storage.database import StorageError
from cortex.storage.estimate_store import FOREVER

logger = logging.getLogger(__name__)

SAYS_WITHIN = 2.0
"""Seconds in which a browser or an editor says what it shows, if it does at all."""
_THE_SAME = 0.5
"""Seconds. Two looks see the same touch if they find it closer together."""
JUST_NOW = 10 * 60_000
"""Milliseconds. Whoever says that it is hard going means the last minutes."""
_AS_THEY_SAID = "hard going, as you said"
"""Under a stretch of the day in which there was no fact that says so."""


class Words(Protocol):
    """What browsers and editors say by themselves."""

    def word(self, program: str) -> tuple[Client, InFront] | None: ...
    def could_say(self, program: str) -> bool: ...


class Following:
    """The only one who tells the estimate anything, and ``places`` where somebody is.

    ``in_front`` names the program that has the keyboard, and ``calling`` says whether somebody is
    on a call. ``wanted`` is whether there is to be an estimate, and while ``paused`` says so
    nobody looks at anything.
    """

    def __init__(
        self,
        clock: Clock,
        *,
        rows: Rows,
        store: Store,
        moment: Moment,
        places: Places,
        words: Words,
        in_front: Callable[[], str],
        calling: Callable[[], bool],
        wanted: Callable[[], bool],
        paused: Callable[[], bool],
    ) -> None:
        self._clock = clock
        self._rows = rows
        self._names = Names(store)
        self.estimate = Estimate(rows, clock, self._names.digest)
        self._moment = moment
        self._places = places
        self._words = words
        self._in_front = in_front
        self._calling = calling
        self._wanted = wanted
        self._paused = paused
        self._told_on = True
        """The estimate goes by this: whether it is told anything."""
        self._call = False
        self._touched: float | None = None
        """When somebody touched this Mac last, as far as a look has seen it."""
        self._with: With | None = None
        """What the estimate was told last."""
        self._failed: float | None = None
        """When something they had started failed last."""
        self._silent: tuple[str, float] | None = None
        """A program in front that does not say what it shows, and since when."""
        self._unheard: dict[str, int] = {}
        """When which program was in front last that is not connected. Unix milliseconds."""

    async def load(self) -> None:
        """Before anybody tells or asks anything. What cannot be read any more is not known."""

        await self._names.load()
        try:
            await self.estimate.load()
        except StorageError as error:
            logger.warning("What was estimated before cannot be read: %s", error)

    async def close(self) -> None:
        """Before the database closes."""

        await self.estimate.close()

    # -- questions ---------------------------------------------------------

    @property
    def on(self) -> bool:
        """The estimate is to be told what the looks see."""

        return self._wanted() and not self._paused()

    def going(self) -> Going:
        """How it goes for them, as far as the rules may know. What counts for hard is their own
        word alone: the facts that speak of it are what the rules look at themselves."""

        if not self.on:
            return Going()
        deep, hard = self.estimate.now().deep, self.their_word() is not None
        return Going(deep=deep, hard=hard, failed=self._failed)

    def their_word(self) -> Said | None:
        """That it is hard going, if they said so and it still holds."""

        now = self._clock.unix_ms()
        rows = self._rows.said(now - HOLDS_MS, now + HOLDS_MS)
        return their_word((Said(*row) for row in rows), now)  # type: ignore[arg-type]

    def of(self, start: int, end: int) -> Measured:
        """What can be told of this time, for whoever draws it. Unix milliseconds."""

        if not self._wanted():
            return Measured()
        told = self.estimate.day(start, end)
        return Measured(
            [Reading(five.end_ms, five.undivided) for five in told.fives],
            [Stretch(piece.start_ms, piece.end_ms) for piece in told.pieces],
            [
                Stretch(hard.start_ms, hard.end_ms, words(hard.fact) if hard.fact else _AS_THEY_SAID)
                for hard in told.hard
            ],
        )

    def pieces(self, start: int, end: int) -> Sequence[Piece]:
        """The pieces of time with one thing that reach into this."""

        return self.estimate.day(start, end).pieces if self._wanted() else ()

    @property
    def piece(self) -> Piece | None:
        """The time with one thing that they are in the middle of."""

        return self.estimate.now().piece if self.on else None

    @property
    def name_in_front(self) -> str:
        """What a person calls the editor or the browser in front, if there is one."""

        return name_of(self._in_front())

    def unheard(self) -> dict[str, int]:
        """Browsers and editors by name that could say what is in them, and are not connected. And
        when each was in front last, in Unix milliseconds."""

        return {
            name_of(program): at for program, at in self._unheard.items()
            if not self._words.could_say(program)
        }  # fmt: skip

    @property
    def reads(self) -> bool:
        """They were with one thing, and have something to read in front of them."""

        return self._with is not None and self._with.reading and self.piece is not None

    def digest(self, name: str) -> str:
        """What stands for this name wherever it is kept."""

        return self._names.digest(name)

    # -- what happens ------------------------------------------------------

    def changed(self) -> None:
        """Somebody has paused Cortex or gone on, or has switched this on or off."""

        if self.on is self._told_on:
            return
        self._told_on = self.on
        if not self.on:
            self.estimate.gone("paused")
            return
        self.estimate.back()
        if self._call:
            self.estimate.gone("on a call")
        # Nobody has looked meanwhile, so the estimate knows nothing of what is in front.
        self._with = self._silent = None
        self.front()

    def look(self, idle: float | None) -> None:
        """Nobody has touched this Mac for so many seconds, or nobody can be there."""

        self.changed()
        if self._paused():
            return
        if idle is None:
            if self.on:
                self.estimate.gone()
            return
        at = self._now()
        self._hear_of_calls(at)
        touched, before = at - idle, self._touched
        if before is not None and touched <= before + _THE_SAME:
            self.front()
            return
        self._touched = touched
        if before is not None and touched - before >= ABSENCE:
            self._moment.finished(at)
        self.front()
        self._places.here()
        if self.on:
            self.estimate.here()

    def seen(self) -> None:
        """A glance of the camera has seen them. That is as good as a touch, and no return."""

        self._touched = self._now()
        self._places.here()
        if self.on:
            self.estimate.here()

    def has_left(self) -> None:
        """It has seen nobody."""

        if self.on:
            self.estimate.gone()

    def front(self) -> None:
        """Something else may be in front now."""

        if self._paused() or passes_by(program := self._in_front()):
            return
        thing, name = self._what_is_in(program)
        self._moment.in_front(name, self._now())
        if self.on and thing is not None and thing != self._with:
            self._with = thing
            self.estimate.turn(thing.thing, thing.role, reading=thing.reading)

    def step(self, *, failed: bool = False) -> None:
        """A step of the task is over: they have saved, something has run or was judged.
        ``failed`` is something that they had started, a test for example."""

        self._moment.step(at := self._now())
        if failed:
            self._failed = at

    def saw(self, look: Look, hard: Sequence[HardGoing]) -> None:
        """This was there to be seen at a look, and this is getting nowhere."""

        if look.file is not None:
            self._places.reads(look.file.path, look.file.line)
        if not self.on:
            return
        for one in hard:
            fact = SameError(one.minutes) if one.minutes else FailedAttempts(one.failed)
            self.estimate.struggling(one.about, one.since, fact)

    def say(self, act: SaidAct) -> int | None:
        """What the person says of a stretch of their day, or of this moment. Returns when that
        was, in Unix milliseconds, or ``None`` if nothing is another now."""

        now, word = self._clock.unix_ms(), self.their_word()
        if act.start is not None and act.end is not None:
            start, end = act.start, act.end
        elif act.take_back:
            if word is None or word.answer != act.word:
                return None
            start, end = word.start_ms, word.end_ms
        else:
            start, end = now - JUST_NOW, now
        try:
            if act.take_back:
                self.estimate.unsaid(act.word, start, end)
            else:
                self.estimate.said(act.word, start, end)
        except ValueError as error:
            logger.warning("Nobody can say that of a stretch of time: %s", error)
            return None
        return start

    # -- forgetting --------------------------------------------------------

    async def begin_anew(self) -> None:
        """Forget all of it, and go on with other names. The days stay as they are."""

        await self.estimate.forget(0, FOREVER)
        await self._names.anew()
        self._with = None
        self.front()

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """Hold still while every row is erased, and then begin with other names."""

        async with self.estimate.erased(), self._names.erased():
            yield
        self._with = None
        self._places.forget()

    # -- inside ------------------------------------------------------------

    def _hear_of_calls(self, at: float) -> None:
        calling = self._calling()
        if calling is self._call:
            return
        self._call = calling
        if not calling:
            self._moment.finished(at)
        if self.on:
            if calling:
                self.estimate.gone("on a call")
            else:
                self.estimate.back()

    def _what_is_in(self, program: str) -> tuple[With | None, str]:
        """What to tell of it, or ``None`` as long as its own word may still come. And a name for
        what is in front, for the moment."""

        silent, self._silent = self._silent, None
        word = None if what_is(program) == "other" else self._words.word(program)
        self._places.turn(word and word[1])
        if what_is(program) == "other":
            return a_program(program), program
        if word is not None:
            window, front = word
            if front.tab is not None:
                return a_page(front.tab), front.tab.page or program
            if front.file is not None:
                thing = a_file(front.file, window.id)
                return thing, str(thing.thing)
        if not self._words.could_say(program):
            if who_answers(program):
                self._unheard[program] = self._clock.unix_ms()
            return SOMETHING, program
        if silent is None or silent[0] != program:
            silent = program, self._now()
            asyncio.get_running_loop().call_later(SAYS_WITHIN + 0.05, self.front)
        self._silent = silent
        return (SOMETHING if self._now() - silent[1] >= SAYS_WITHIN else None), program

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


__all__ = ["SAYS_WITHIN", "Following", "Words"]

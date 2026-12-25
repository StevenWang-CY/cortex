"""What somebody is with, told to the estimate as it happens.

It is asked for together with the looks of :mod:`cortex.services.suggesting.suggestions` and has no
timer of its own. Between two looks the browsers and the editors say by themselves what comes to
their front. The same news tell :mod:`~cortex.services.suggesting.moment` when somebody has
finished with something. That goes on when the estimate is switched off, and stops in a pause.

Whatever is told here is kept as a digest and as stretches of time, on this Mac alone.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Protocol

from cortex.application.clock import Clock
from cortex.libs.ports.clients import Client
from cortex.libs.schemas.context import InFront
from cortex.libs.schemas.views import SaidAct
from cortex.services.context_engine.known import KnownPrograms
from cortex.services.estimate import (
    Estimate,
    FailedAttempts,
    Five,
    Piece,
    Rows,
    Said,
    SameError,
    called,
    words,
)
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
from cortex.services.following.silent import Silent
from cortex.services.keeping.presence import THE_SAME
from cortex.services.keeping.today import Measured
from cortex.services.noticing import Going, HardGoing, Look
from cortex.services.presentation.facts import Reading, Stretch
from cortex.services.presentation.focus import HALF_HOUR_MS, FocusFacts
from cortex.storage.database import StorageError
from cortex.storage.estimate_store import FOREVER

logger = logging.getLogger(__name__)

SAYS_WITHIN = 2.0
"""Seconds in which a browser or an editor says what it shows, if it does at all. After that, the
next look takes it for something of which nobody can tell what it is."""
JUST_NOW = HALF_HOUR_MS
"""Milliseconds. Whoever says how it was, without saying when, means the last half hour."""
A_WHILE = 5 * 60
"""Seconds with one thing, and it is worth saying since when. Before that it is only said of
somebody who was with nothing else at all."""
_AS_THEY_SAID = "hard going, as you said"
"""Under a stretch of the day in which there was no fact that says so."""
_NOTHING_KNOWN = FocusFacts(0, unknown="too little seen")


class Words(Protocol):
    """What browsers and editors say by themselves."""

    def word(self, program: str) -> tuple[Client, InFront] | None: ...
    def could_say(self, program: str) -> bool: ...


class Following:
    """The only one who tells the estimate anything, and ``places`` where somebody is.

    ``in_front`` names the program that has the keyboard, and ``known`` says what it is. ``goal`` is
    what they have named, and ``calling`` says whether somebody is on a call. ``wanted`` is whether
    there is to be an estimate, and while ``paused`` says so nobody looks at anything. ``silent``
    remembers which programs did not say what is in them.

    Films, mail, chat and news are no work. The estimate is told of them like of everything else,
    but they are no piece of the day, no place to go back to and no time on a goal.
    """

    def __init__(
        self,
        clock: Clock,
        *,
        rows: Rows,
        names: Names,
        places: Places,
        known: KnownPrograms,
        words: Words,
        silent: Silent,
        in_front: Callable[[], str],
        goal: Callable[[], str],
        calling: Callable[[], bool],
        wanted: Callable[[], bool],
        paused: Callable[[], bool],
    ) -> None:
        self._clock = clock
        self._rows = rows
        self._names = names
        self.estimate = Estimate(rows, clock, names.digest)
        self._places = places
        self._known = known
        self._words = words
        self._silent = silent
        self._in_front = in_front
        self._goal = goal
        self._calling = calling
        self._wanted = wanted
        self._paused = paused
        self._told_on = True
        """The estimate goes by this: whether it is told anything."""
        self._call = False
        self._away = False
        """The camera sees that they look at no screen."""
        self._touched: float | None = None
        """When somebody touched this Mac last, as far as a look has seen it."""
        self._with: With | None = None
        """What the estimate was told last."""
        self._since = 0
        """When that came to the front, or when they were on a call last. Unix milliseconds."""
        self._expected: tuple[str, float] | None = None
        """A program in front whose word may still come, and since when."""
        self._stood = _NOTHING_KNOWN
        """How it stood when somebody was there last."""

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
        deep = self.estimate.now().deep and not self.aside
        return Going(deep=deep, hard=self.their_word() is not None)

    def their_word(self) -> Said | None:
        """That it is hard going, if they said so and it still holds."""

        now = self._clock.unix_ms()
        rows = self._rows.said(now - HOLDS_MS, now + HOLDS_MS)
        return their_word((Said(*row) for row in rows), now)  # type: ignore[arg-type]

    def said_last(self) -> Said | None:
        """What they have said last of how it was, if it was in the last half hour or still holds."""

        now = self._clock.unix_ms()
        rows = self._rows.said(now - HOLDS_MS, now + HOLDS_MS)
        words = [Said(*row) for row in rows if row[2] != "not one thing"]  # type: ignore[arg-type]
        last = max(words, key=lambda word: (word.end_ms, word.at_ms), default=None)
        if last is None or (last.answer != "hard" and now - last.at_ms >= JUST_NOW):
            return None
        return last

    @property
    def aside(self) -> bool:
        """What is in front of them is no work, as far as anybody can tell."""

        return self._with is not None and self._with.role == "aside"

    @property
    def nobody_knows(self) -> bool:
        """Nobody can tell what is in the program in front of them. If it plays, that may be a film:
        Safari does not say, and most players nobody here has heard of."""

        return self._with is None or not self._with.told

    def of(self, start: int, end: int) -> Measured:
        """What can be told of this time, for whoever draws it. Unix milliseconds."""

        if not self._wanted():
            return Measured(estimated=False)
        told = self.estimate.day(start, end)
        return Measured(
            [Reading(five.end_ms, five.undivided) for five in told.fives if not five.aside],
            [Stretch(piece.start_ms, piece.end_ms) for piece in _at_work(told.pieces, told.fives)],
            [
                Stretch(hard.start_ms, hard.end_ms, called(hard.fact) if hard.fact else _AS_THEY_SAID)
                for hard in told.hard
            ],
            self._asides(told.fives, end),
        )

    def asides(self, start: int, end: int) -> Sequence[Stretch]:
        """Films, mail, chat and news within this time."""

        fives = self.estimate.day(start, end).fives if self._wanted() else ()
        return self._asides(fives, end)

    def pieces(self, start: int, end: int) -> Sequence[Piece]:
        """The pieces of time with one thing that reach into this."""

        if not self._wanted():
            return ()
        told = self.estimate.day(start, end)
        return _at_work(told.pieces, told.fives)

    @property
    def piece(self) -> Piece | None:
        """The time with one thing that they are in the middle of."""

        piece = self.estimate.now().piece if self.on and not self.aside else None
        if piece is None:
            return None
        fives = self.estimate.day(piece.start_ms, piece.end_ms).fives
        return next(iter(_at_work([piece], fives)), None)

    def stands(self) -> FocusFacts:
        """How it stands, for the page that says so. While nobody is there it stays as it was:
        somebody who comes back to this page wants to read of the time before, and not that they
        were away."""

        now = self.estimate.now()
        if now.unknown == "nobody there":
            return self._stood
        piece, long = now.piece, now.piece is not None and now.piece.seconds >= A_WHILE
        since = piece.start_ms if piece is not None and (long or now.undivided == 1.0) else None
        # Whoever waits for an agent touches little. What goes on is known all the same.
        goes_on = now.unknown == "too little seen" and since is not None
        self._stood = FocusFacts(
            0,
            unknown=None if goes_on else now.unknown,
            # Nobody else needs the name, and in a pause nobody asks what is in front.
            front=self._known.name_of(self._in_front()) if now.unknown == "not told" else "",
            since=since,
            denied=now.denied,
            hard=words(now.why) if now.why is not None and not isinstance(now.why, Said) else "",
        )
        return self._stood

    @property
    def waits(self) -> bool:
        """They are in the middle of a piece, and have something in front of them that needs no
        touch: a page they read, or an editor or a terminal in which an agent works for them."""

        return self.piece is not None

    # -- what happens ------------------------------------------------------

    def changed(self) -> None:
        """Somebody has paused Cortex or gone on, or has switched this on or off."""

        if self.on is self._told_on:
            return
        self._told_on = self.on
        if not self.on:
            self.estimate.gone("paused")
            self._silent.turn("")
            return
        self.estimate.back()
        if self._call:
            self.estimate.gone("on a call")
        # Nobody has looked meanwhile, so the estimate knows nothing of what is in front.
        self._with = self._expected = None
        self._away = False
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
        self._hear_of_calls()
        touched, before = self._now() - idle, self._touched
        if before is not None and touched <= before + THE_SAME:
            self.front()
            return
        self._touched = touched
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

        self.looks_away(False)
        if self.on:
            self.estimate.gone()

    def looks_away(self, away: bool) -> None:
        """It sees that they look at no screen, or at one again. What is in front of them then is a
        phone, paper or somebody else, and nobody can tell which."""

        if away is self._away:
            return
        self._away = away
        if not self.on:
            return
        if away:
            self.estimate.turn(None, "away")
        elif self._with is None:
            self.front()
        else:
            self.estimate.turn(self._with.thing, self._with.role, reading=self._with.reading)

    def front(self) -> None:
        """Something else may be in front now."""

        if self._paused() or passes_by(program := self._in_front()):
            return
        thing = self._what_is_in(program)
        if not self.on or thing is None:
            return
        self._silent.turn(program if thing == SOMETHING else "")
        if thing != self._with:
            self._with, self._since = thing, self._clock.unix_ms()
            if not self._away:
                self.estimate.turn(thing.thing, thing.role, reading=thing.reading)

    def saw(self, look: Look, hard: Sequence[HardGoing]) -> None:
        """This was there to be seen at a look, and this is getting nowhere."""

        if look.file is not None:
            self._places.reads(look.file.path, look.file.line)
        if not self.on:
            return
        for one in hard:
            fact = SameError(one.minutes) if one.minutes else FailedAttempts(one.failed)
            self.estimate.struggling(one.about, one.since, fact)

    def hear(self, act: SaidAct) -> int | None:
        """What the person says of a stretch of their day, or of this moment. Returns when that
        was, in Unix milliseconds, or ``None`` if nothing is another now."""

        if not self._wanted():
            return None
        now, word = self._clock.unix_ms(), self.said_last()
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
        self._know_nothing()
        self.front()

    async def forget_between(self, first: int, until: int) -> None:
        """Forget what was between these two moments. What is in front now is told anew, because it may
        have been there since then."""

        await self.estimate.forget(first, until)
        self._silent.forget_between(first, until)
        self._places.forget_between(first, until)
        self._with, self._expected, self._stood = None, None, _NOTHING_KNOWN
        self.front()

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """Hold still while every row is erased, and then begin with other names."""

        async with self.estimate.erased(), self._names.erased():
            yield
        self._know_nothing()
        self._places.forget()

    # -- inside ------------------------------------------------------------

    def _hear_of_calls(self) -> None:
        calling = self._calling()
        if calling is self._call:
            return
        # Of a call nobody can tell what it was about, also if it is in the program for chats.
        self._call, self._since = calling, self._clock.unix_ms()
        if self.on:
            if calling:
                self.estimate.gone("on a call")
            else:
                self.estimate.back()

    def _know_nothing(self) -> None:
        self._with = self._expected = None
        self._silent.forget()
        self._stood = _NOTHING_KNOWN

    def _what_is_in(self, program: str) -> With | None:
        """What to tell of it, or ``None`` as long as nobody knows what it is, or its own word may
        still come."""

        expected, self._expected = self._expected, None
        if not self._known.knows(program):
            return None
        if self._known.what_is(program) == "other":
            self._places.turn(None)
            return a_program(program, self._goal())
        if (word := self._words.word(program)) is not None:
            window, front = word
            if front.tab is not None:
                page = a_page(front.tab, self._goal())
                self._places.turn(None if page.role == "aside" else front)
                return page
            if front.file is not None:
                self._places.turn(front)
                return a_file(front.file, window.id)
        self._places.turn(None)
        if not self._words.could_say(program):
            return SOMETHING
        if expected is None or expected[0] != program:
            expected = program, self._now()
        self._expected = expected
        return SOMETHING if self._now() - expected[1] >= SAYS_WITHIN else None

    def _asides(self, fives: Sequence[Five], until: int) -> list[Stretch]:
        """Where most of five minutes was no work. The last of them are not told yet, so what is in
        front now counts from when it came."""

        found = [Stretch(five.start_ms, five.end_ms) for five in fives if five.aside]
        since, now = max([self._since, *(five.end_ms for five in fives[-1:])]), self._clock.unix_ms()
        if self.aside and not self._call and since < now <= until:
            found.append(Stretch(since, now))
        return found

    def _now(self) -> float:
        """Seconds on a clock that is never set and goes on while the Mac sleeps."""

        return self._clock.continuous_ns() / 1_000_000_000


def _at_work(pieces: Sequence[Piece], fives: Sequence[Five]) -> list[Piece]:
    """Without those of which most was none."""

    def is_aside(piece: Piece) -> bool:
        of_it = [five.aside for five in fives if piece.start_ms <= five.start_ms < piece.end_ms]
        return 2 * sum(of_it) > len(of_it)

    return [piece for piece in pieces if not is_aside(piece)]


__all__ = ["SAYS_WITHIN", "Following", "Words"]

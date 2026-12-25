"""With what somebody has been, for how long, and what is hard going: one object that is told
and asked.

It is told what is in front, that somebody is there, when nobody can tell, what is hard going,
and what the person says. It has no loop, no thread, and no clock but the one it is given.
Whatever is due is seen to at the next call. What was in front is remembered for some
minutes, and only as a digest. What is kept are a few rows: a number for every five minutes,
and stretches of time.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date, tzinfo
from typing import TYPE_CHECKING, Literal, NamedTuple, get_args

from cortex.services.estimate import focus, weeks
from cortex.services.estimate.focus import KEPT, WINDOW, Sitting
from cortex.services.estimate.fronts import ABSENCE, Front, Home, InFront, Role, Watch, Whose
from cortex.services.estimate.hard import (
    FRESH,
    HOLDS_MS,
    Answer,
    Fact,
    Said,
    Sign,
    fact_of,
    their_word,
)
from cortex.services.estimate.rows import FiveRow, HardRow, PieceRow, Rows
from cortex.services.estimate.told import FIVE_MS, Five, Hard, Piece, Told, tell
from cortex.services.estimate.weeks import Usual

if TYPE_CHECKING:
    from cortex.application.clock import Clock

SECOND = 1_000_000_000

# -- what it says ---------------------------------------------------------------------


Away = Literal["nobody there", "on a call", "paused"]
Unknown = Away | Literal["not told", "too little seen"]
"""Why nobody can tell how undivided somebody's time is just now. ``not told`` is what is in
front: a browser or an editor does not say which page or file it shows."""


class Now(NamedTuple):
    """How it is at this moment. Most of it is unknown for most of the day."""

    undivided: float | None
    """The last five minutes: 1 for one thing, 0.5 for the middle of real work."""
    unknown: Unknown | None
    """Why that cannot be told, if it cannot."""
    piece: Piece | None
    """The time with one thing, if it is not over."""
    deep: bool
    """They have been with one thing for ten minutes, and are with it now."""
    why: Fact | Said | None
    """What says that it is hard going."""
    denied: bool = False
    """They are with one thing, as far as was seen, and have said themselves that they are not."""

    @property
    def hard(self) -> bool:
        return self.why is not None


class Estimate:
    """``digest`` makes a name of a name that tells nothing to anybody without the key.

    All calls come from one thread. :meth:`load` comes first.
    """

    def __init__(self, rows: Rows, clock: Clock, digest: Callable[[str], str]) -> None:
        self._rows = rows
        self._clock = clock
        self._digest = digest
        self._watch = Watch()
        self._sitting = Sitting()
        """Everything before what the watch still holds."""
        self._signs: dict[str, Sign] = {}
        self._held: Away | None = None
        """A call or a pause goes on. No touch ends it."""
        self._open = False
        """There are open rows on the disk."""
        self._usual: tuple[date, tzinfo, tuple[Usual, ...]] | None = None
        """Of the day it was asked for, and by which clocks."""
        self._wall_ms = clock.unix_ms()
        self._at, self._slept = self._time()
        self._sure_until = self._at
        """Nothing can change any more about the time before."""

    # -- beginning and end ----------------------------------------------------------

    async def load(self) -> None:
        """Take up what was written down.

        If Cortex was gone for less than five minutes, a piece goes on as soon as they are with
        the same thing. What nobody saw in between is not known.
        """

        pieces, hard = await self._rows.load()
        at = self._catch_up()
        # What ends later than now was written before somebody set the clock back.
        last = [row for row in pieces[-1:] if row[1] <= self._wall_ms]
        for start_ms, end_ms, seconds, thing, until_ms, home in last:
            start, end, until = (
                at - (self._wall_ms - ms) / 1000 for ms in (start_ms, end_ms, until_ms)
            )
            self._watch = Watch(last=until - ABSENCE)
            piece = focus.Piece(thing, start, end, seconds)
            self._sitting = Sitting(Home(home, bool(home), Whose(thing)), (), (piece,), start)
        over = [row for row in pieces[: len(pieces) - len(last)] if row[3] and row[2] >= KEPT]
        self._open = bool(pieces)
        self._keep(
            (), [*((*row[:4], 0, "") for row in over), *last], [(*row[:4], False) for row in hard]
        )
        self._catch_up()

    async def close(self) -> None:
        """Write down how far everything has got. Then the database may be closed."""

        self._write_down(self._catch_up(gone=True), is_last=True)
        await self._rows.written()

    async def written(self) -> None:
        """Returns once a crash can undo nothing of what was told, or once it is sure that the disk
        does not take it. Then it is written later."""

        await self._rows.written()

    # -- told -------------------------------------------------------------------------

    def turn(self, thing: str | None, role: Role = "work", *, reading: bool = False) -> None:
        """This is in front from now on.

        ``thing`` names a repository, a document or a site, never a title: titles carry prices
        and unread messages. If a browser or an editor does not say which page or file it
        shows, ``thing`` is ``None``: the program alone says too little. Then they are with
        something else, and nobody can tell what. ``reading`` is for whatever is read or
        watched, a page, a document or a film. There somebody may be still for five minutes,
        and elsewhere for two.

        The shell of the system, Spotlight, the Dock, the screen saver and Cortex itself only
        pass by and are not told. If the camera sees that they look at no screen, that is ``away``
        and has no ``thing``.
        """

        shown = InFront("", role, True) if role == "away" else InFront(reading=reading)
        if thing is not None:
            shown = InFront(self._digest(thing), role, reading)
        if shown != self._watch.shown:
            at = self._catch_up()
            self._are_over(self._watch.turn(at, shown))

    def here(self) -> None:
        """Somebody touched this Mac since the last time: a key, a click, a turn of the wheel
        or a movement. Without it nothing is known. During a call or a pause it says nothing."""

        if self._held is None:
            at = self._catch_up(sure=True)
            self._are_over(self._watch.here(at))

    def gone(self, why: Away = "nobody there") -> None:
        """From the last touch on nobody can tell.

        If the screen is locked or the display sleeps, that ends with the next touch. A call
        and a pause go on until :meth:`back`, whatever is touched. In a pause nobody looks at
        what is in front, so afterwards that has to be told anew. That the Mac slept, this
        finds out by itself.
        """

        at = self._catch_up(gone=True)
        if why != "nobody there":
            self._held = why
        if why == "paused":
            self._are_over(self._watch.turn(at, InFront()))

    def back(self) -> None:
        """The call or the pause is over. If one of them goes on when the other ends, that has to
        be told again."""

        self._held = None

    def struggling(self, about: str, since: float, fact: Fact) -> None:
        """Something is hard going, and can be pointed at. To be told at every look that sees
        it: the same error, worked beside for eight minutes, or a second failed attempt within
        half an hour.

        ``since`` is in seconds of ``Clock.continuous_ns``. The stretch ends with the last look
        that saw it, and goes on if it is seen again within five minutes. It does not reach
        over a break, and has only what was counted after that.
        """

        at, name = self._catch_up(), self._digest(about)
        if name in self._signs and at - self._signs[name].end >= ABSENCE:
            self._write_down(at)
        if name in self._signs:
            self._signs[name] = self._signs[name].goes_on(at, fact)
        else:
            self._signs[name] = Sign.begins(since, self._until(at).began, at, fact)

    def said(self, answer: Answer, start_ms: int, end_ms: int) -> None:
        """What the person says about a stretch wins over what was measured. If they say that
        it is hard going just now, let the stretch end now: that holds for two hours.

        Raises ``ValueError`` if that is no stretch of time, or one that is yet to come.
        """

        self._catch_up()
        if answer not in get_args(Answer):
            raise ValueError(f"nobody can say {answer!r} of a stretch of time")
        # Somebody may have set the clock back by an hour or so.
        if not 0 <= start_ms < end_ms < self._wall_ms + HOLDS_MS:
            raise ValueError("a stretch of time ends after it begins, and not in the future")
        self._rows.say((start_ms, end_ms, answer, self._wall_ms))
        self._usual = None

    def unsaid(self, answer: Answer, start_ms: int, end_ms: int) -> None:
        """They take the word back, and everything is as it was before."""

        self._rows.unsay(start_ms, end_ms, answer)
        self._usual = None

    # -- asked ------------------------------------------------------------------------

    def now(self) -> Now:
        at = self._catch_up()
        sitting, there = self._until(at), self._watch.there(at)
        began_ms = self._wall_ms if sitting.began is None else self._ms(sitting.began)
        said = self._said(min(began_ms, self._wall_ms - HOLDS_MS), self._wall_ms + HOLDS_MS)
        # Here as well they have the last word: if they said that it was not one thing, it is
        # none for as long as it goes on.
        seen = [self._told(piece) for piece in sitting.pieces[-1:] if piece.thing]
        told = tell(
            (),
            seen,
            [
                Hard(self._ms(sign.start), self._ms(sign.end), sign.fact)
                for sign in self._signs.values() if at - sign.end <= FRESH
            ],
            said,
        )
        undivided = sitting.undivided(at) if there else None
        facts = [hard.fact for hard in told.hard if hard.fact is not None]
        return Now(
            undivided=undivided,
            unknown=self._unknown(there) if undivided is None else None,
            piece=told.pieces[0] if told.pieces else None,
            deep=there and bool(told.pieces) and sitting.pieces[-1].is_deep,
            why=facts[-1] if facts else their_word(said, self._wall_ms),
            denied=bool(seen) and not told.pieces,
        )

    def day(self, start_ms: int, end_ms: int) -> Told:
        """What can be told of this time, or of any other. What still goes on is told as far
        as it has come."""

        at = self._catch_up()
        pieces = [Piece(*row) for row in self._rows.pieces(start_ms, end_ms)]
        pieces += (self._told(piece) for piece in self._until(at).pieces if piece.is_kept)
        hard = [
            Hard(start, end, fact_of(kind, number))
            for start, end, kind, number in self._rows.hard(start_ms, end_ms)
        ]
        hard += (
            Hard(self._ms(sign.start), self._ms(sign.end), sign.own)
            for sign in self._signs.values() if sign.is_told
        )
        return tell(
            [
                Five(at_ms, percent / 100, aside)
                for at_ms, percent, aside in self._rows.fives(start_ms, end_ms)
            ],
            [p for p in pieces if p.start_ms < end_ms and p.end_ms > start_ms],
            [h for h in hard if h.start_ms < end_ms and h.end_ms > start_ms],
            self._said(start_ms, end_ms),
        )

    def usual_day(self, zone: tzinfo) -> tuple[Usual, ...]:
        """How undivided every half hour of their days usually is. It is made once a day, and
        again when something was forgotten or said, or in another time zone."""

        self._catch_up()
        today = weeks.day_of(self._wall_ms, zone)
        if self._usual is None or self._usual[:2] != (today, zone):
            self._usual = today, zone, tuple(weeks.usual(self._days(zone), today))
        return self._usual[2]

    # -- forgetting -------------------------------------------------------------------

    async def forget(self, start_ms: int, end_ms: int) -> None:
        """Forget this time: here at once, and in the file before this returns.

        Whatever reaches into it goes as a whole. To keep no more than a season, forget
        everything from 0 until then.
        """

        at = self._catch_up()
        sitting = self._until(at)
        begins = [piece.start for piece in sitting.pieces]
        begins += [span.start for span in sitting.recent]
        begins += [sign.start for sign in self._signs.values()]
        if begins and start_ms < self._wall_ms and end_ms > self._ms(min(begins)):
            self._begin()
            # What is open on the disk ends with the last five minutes, maybe before this time.
            self._keep((), (), ())
        self._usual = None
        await self._rows.erase(start_ms, end_ms)

    @asynccontextmanager
    async def erased(self) -> AsyncIterator[None]:
        """Hold still while every row is erased, and then know nothing of what was in them.

        For ``StorageMaintenance.when_erased("derived", estimate.erased)``.
        """

        async with self._rows.erased():
            yield
            self._begin()
            self._usual = None

    # -- what is due ------------------------------------------------------------------

    def _catch_up(self, *, sure: bool = False, gone: bool = False) -> float:
        """What time it is, after seeing to everything that was due before.

        Somebody who has not touched anything for a while may be reading, or may have left.
        That shows as soon as they touch something again, and for that this is ``sure``, or
        when they have not for too long. Until then nothing is written down about that time.
        """

        slept = self._slept
        self._wall_ms = self._clock.unix_ms()
        self._at, self._slept = self._time()
        if gone or self._slept - slept > 1.0 or not self._watch.there(self._at):
            self._are_over(self._watch.gone())
            sure = True
        if sure:
            self._see_to_fives()
        if self._watch.left(self._at):
            self._they_have_left()
        return self._at

    def _are_over(self, fronts: Iterable[Front]) -> None:
        for front in fronts:
            self._sitting = self._sitting.after(front)

    def _see_to_fives(self) -> None:
        """Every five minutes by the clock on the wall that are over."""

        since, self._sure_until = self._sure_until, self._at
        # Only the time that has really passed, whatever that clock was set to.
        since_ms = self._wall_ms - round((self._at - since) * 1000)
        for end_ms in range((since_ms // FIVE_MS + 1) * FIVE_MS, self._wall_ms + 1, FIVE_MS):
            end = self._at - (self._wall_ms - end_ms) / 1000
            if end - since > WINDOW:
                break
            self._five_minutes_are_over(end, end_ms - FIVE_MS)

    def _five_minutes_are_over(self, at: float, start_ms: int) -> None:
        sitting = self._until(at)
        undivided, aside = sitting.undivided(at), sitting.is_aside(at)
        # Somebody who watches a film may touch nothing for minutes. It was a film all the same.
        fives = [] if undivided is None and not aside else [
            (start_ms, round(100 * (undivided or 0.01)), aside)
        ]
        self._write_down(at, fives)
        self._are_over(self._watch.cut(self._sitting.home))

    def _write_down(
        self, at: float, fives: Sequence[FiveRow] = (), *, is_last: bool = False
    ) -> None:
        """Keep what is over, and how far everything else has got."""

        over, sitting = len(self._sitting.pieces) - 1, self._until(at)
        seen = at if self._watch.there(at) or self._watch.last is None else self._watch.last
        # It goes on without a row until the next ones are written.
        back_by = self._ms(seen + ABSENCE + (0.0 if is_last else WINDOW))
        still_open = back_by, sitting.home.thing if sitting.home.is_work else ""
        self._signs, signs = {}, self._signs
        hard = []
        for about, sign in signs.items():
            still = at - sign.end < ABSENCE
            if still:
                self._signs[about] = sign
            if sign.is_told:
                hard.append(self._hard_row(sign, still))
        self._keep(
            fives,
            [
                self._piece_row(piece, *(still_open if place >= over else ()))
                for place, piece in enumerate(sitting.pieces)
                if piece.is_kept or piece is sitting.pieces[-1]
            ],
            hard,
        )
        self._sitting = replace(self._sitting, pieces=self._sitting.pieces[-1:])

    def _they_have_left(self) -> None:
        """They have been away for five minutes. That ends everything."""

        self._keep(
            (),
            [self._piece_row(piece) for piece in self._until(self._at).pieces if piece.is_kept],
            [self._hard_row(sign, False) for sign in self._signs.values() if sign.is_told],
        )
        self._begin()

    def _begin(self) -> None:
        self._watch = Watch(self._watch.shown)
        self._sitting = Sitting()
        self._signs = {}

    def _keep(
        self,
        fives: Sequence[FiveRow],
        pieces: Sequence[PieceRow],
        hard: Sequence[HardRow],
    ) -> None:
        if fives or pieces or hard or self._open:
            self._rows.keep(fives, pieces, hard)
            self._open = any(row[4] for row in (*pieces, *hard))

    # -- reading ----------------------------------------------------------------------

    def _until(self, at: float) -> Sitting:
        """How it stands, with everything that was in front until then."""

        sitting = self._sitting
        for front in self._watch.until(at):
            sitting = sitting.after(front)
        return sitting

    def _days(self, zone: tzinfo) -> dict[date, dict[int, float]]:
        """How undivided it was at work, for every day that is kept."""

        fives = self.day(0, self._wall_ms).fives
        return weeks.by_day(((f.start_ms, f.undivided) for f in fives if not f.aside), zone)

    def _said(self, start_ms: int, end_ms: int) -> list[Said]:
        return [Said(*row) for row in self._rows.said(start_ms, end_ms)]  # type: ignore[arg-type]

    def _unknown(self, there: bool) -> Unknown:
        if not there:
            return self._held or "nobody there"
        shown = self._watch.shown
        return "too little seen" if shown.thing or shown.role == "away" else "not told"

    def _told(self, piece: focus.Piece) -> Piece:
        return Piece(self._ms(piece.start), self._ms(piece.end), int(piece.known))

    def _piece_row(self, piece: focus.Piece, back_by: int = 0, home: str = "") -> PieceRow:
        return (*self._told(piece), piece.thing, back_by, home)

    def _hard_row(self, sign: Sign, still: bool) -> HardRow:
        fact = sign.own
        return self._ms(sign.start), self._ms(sign.end), fact.kind, fact.number, still

    def _ms(self, at: float) -> int:
        """That moment by the clock on the wall, as it is set now."""

        return self._wall_ms - round((self._at - at) * 1000)

    def _time(self) -> tuple[float, float]:
        """Seconds on the clock that goes on during sleep, and how many of them were slept."""

        at, awake = self._clock.continuous_ns(), self._clock.monotonic_ns()
        return at / SECOND, (at - awake) / SECOND

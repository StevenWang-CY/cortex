"""How undivided the last five minutes were, and since when somebody is with one thing.

::

    H         = - sum of p ln p      p: the share of the known time that went to each thing
    undivided = 1 / (1 + H / MIDDLE)

One thing is 1, and what is in the middle of real work is 0.5. It is the same for everybody.
Against each person's own usual it would tell less. It says what was in front, not whether
that was the right thing and not what went on in a mind.

If the camera sees that they look at no screen, that is a thing of its own among the others. If they
do so for more than two of the five minutes, nobody can tell what they are with.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from math import log

from cortex.services.estimate.fronts import LOOK, Front, Home, Span
from cortex.services.estimate.numbers import MIDDLE

WINDOW = 5 * 60.0
KNOWN = 3 * 60.0
"""So much of the five minutes has to be known, and spent with a screen."""

DEEP = 10 * 60.0
"""After so long with one thing Cortex holds back."""
KEPT = 15 * 60.0
"""So long a piece is worth a row, and words."""


def spent(spans: Iterable[Span], now: float) -> dict[str, float]:
    """The seconds of the last five minutes that went to each thing."""

    found: dict[str, float] = {}
    for span in spans:
        seconds = min(span.end, now) - max(span.start, now - WINDOW)
        if seconds > 0:
            found[span.thing] = found.get(span.thing, 0.0) + seconds
    return found


def undivided(spans: Iterable[Span], now: float) -> float | None:
    """1 for one thing, towards 0 for many. ``None`` if too little is known."""

    seconds_of = spent((span for span in spans if span.thing or span.away), now)
    each = seconds_of.values()
    known = sum(each)
    # What has no name here is what they looked at beside the screen.
    if known < KNOWN or "" in seconds_of and known - seconds_of[""] < KNOWN:
        return None
    spread = -sum(seconds / known * log(seconds / known) for seconds in each)
    return 1.0 / (1.0 + spread / MIDDLE)


@dataclass(frozen=True, slots=True)
class Piece:
    """Time with one thing.

    Looks elsewhere do not end it if none of them takes more than a minute, and all of them
    together no more than a tenth of it, or a minute while it is young. An absence of five
    minutes does. Time in it that is not known belongs to its span, but not to ``known``.
    """

    thing: str
    """Empty if nobody can tell what it was. Nobody hears of such a piece."""
    start: float
    end: float
    """When they were last with it."""
    known: float
    """Seconds, with the looks elsewhere."""
    elsewhere: float = 0.0
    looks: tuple[Span, ...] = ()
    """Where they have been since the end."""

    @property
    def is_deep(self) -> bool:
        """They have been with it for long, and are with it now."""

        return bool(self.thing) and self.known >= DEEP and not self.looks

    @property
    def is_kept(self) -> bool:
        return bool(self.thing) and self.known >= KEPT

    def then(self, span: Span) -> tuple[Piece, ...]:
        """This piece after they were with something. If others follow, it is over."""

        looked = sum(look.seconds for look in self.looks)
        if span.thing == self.thing:
            return (
                Piece(
                    self.thing, self.start, span.end,
                    known=self.known + looked + span.seconds, elsewhere=self.elsewhere + looked,
                ),
            )
        looks = (*self.looks, span)
        looked += span.seconds
        most = max(LOOK, (self.known + looked) / 10)
        if looked <= LOOK and self.elsewhere + looked <= most:
            return (replace(self, looks=looks),)
        # They have left it. What they went to begins with the first look.
        return (replace(self, looks=()), *follow((), looks))


def follow(pieces: tuple[Piece, ...], spans: Iterable[Span]) -> tuple[Piece, ...]:
    """The pieces after these spans. All but the last are over."""

    for span in spans:
        if pieces:
            pieces = (*pieces[:-1], *pieces[-1].then(span))
        else:
            pieces = (Piece(span.thing, span.start, span.end, span.seconds),)
    return pieces


@dataclass(frozen=True, slots=True)
class Sitting:
    """The time since the last break, as far as it still matters."""

    home: Home = Home()
    recent: tuple[Span, ...] = ()
    """What somebody was with in the last five minutes."""
    pieces: tuple[Piece, ...] = ()
    """All but the last are over."""
    began: float | None = None

    def after(self, front: Front) -> Sitting:
        """The same once this was in front."""

        end = front.known[-1][1]
        spans = [Span(*part, front.thing) for part in front.known]
        lately = (spent((*self.recent, *spans), span.end)[front.thing] for span in spans)
        whose, home = self.home.take(front, lately)
        before = self
        if home.is_work and not self.home.is_work and self.home.thing:
            before = self._called(self.home.thing, front.thing)
        spans = [Span(*part, whose.thing, whose.aside, whose.away) for part in front.known]
        recent = [span for span in before.recent if span.end > end - WINDOW]
        for span in spans:
            last = recent[-1] if recent else span
            if (last.end, last.thing, last.aside, last.away) == (span.start, *whose):
                span = Span(recent.pop().start, span.end, span.thing, span.aside, span.away)
            recent.append(span)
        began = spans[0].start if self.began is None else self.began
        return Sitting(home, tuple(recent), follow(before.pieces, spans), began)

    def _called(self, old: str, new: str) -> Sitting:
        """The work has come that something else stood for."""

        def called(spans: Iterable[Span]) -> tuple[Span, ...]:
            return tuple(replace(s, thing=new) if s.thing == old else s for s in spans)

        return replace(
            self,
            recent=called(self.recent),
            pieces=tuple(
                replace(p, thing=new if p.thing == old else p.thing, looks=called(p.looks))
                for p in self.pieces
            ),
        )

    def undivided(self, now: float) -> float | None:
        return undivided(self.recent, now)

    def is_aside(self, now: float) -> bool:
        """Most of the last five minutes, for as long as somebody was there, went to mail, chat, a
        film or a game. What does not say what it is may have been anything."""

        def seconds(aside: bool) -> float:
            these = (span for span in self.recent if (bool(span.thing) and span.aside) is aside)
            return sum(spent(these, now).values())

        return seconds(True) > seconds(False)

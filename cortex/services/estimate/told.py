"""What can be told of a day: what was measured, and what the person said about it.

The person has the last word. What was measured stays as it was written, and the two are
read together each time, so a word that is taken back leaves no trace.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import NamedTuple, Protocol, TypeVar

from cortex.services.estimate.hard import Fact, Said

FIVE_MS = 5 * 60_000


class Five(NamedTuple):
    """Five minutes by the clock on the wall, and how undivided they were at their end."""

    start_ms: int
    undivided: float
    aside: bool = False
    """Most of it went to mail, chat, a film or a game. Nobody asks how undivided that was, and it
    may not be known."""

    @property
    def end_ms(self) -> int:
        return self.start_ms + FIVE_MS


class Piece(NamedTuple):
    """Time with one thing, from when until when, and how much of it is known."""

    start_ms: int
    end_ms: int
    seconds: int


class Hard(NamedTuple):
    """Something was hard going, by this fact, or only because they said so."""

    start_ms: int
    end_ms: int
    fact: Fact | None


class Told(NamedTuple):
    """All of it in the order of time. Five minutes that are not in it are not known."""

    fives: tuple[Five, ...] = ()
    pieces: tuple[Piece, ...] = ()
    hard: tuple[Hard, ...] = ()


class _Stretch(Protocol):
    @property
    def start_ms(self) -> int: ...
    @property
    def end_ms(self) -> int: ...


S = TypeVar("S", bound=_Stretch)


def tell(
    fives: Iterable[Five], pieces: Iterable[Piece], hard: Iterable[Hard], said: Iterable[Said]
) -> Told:
    """Read it all together, each word in the order in which it was said.

    "Not one thing" takes away what was undivided about its time, and every piece that reaches
    into it. "Hard" makes it a hard stretch, and "easy" takes away every hard stretch that
    reaches into it. "Usual" changes nothing about what was measured.
    """

    fives, pieces, hard = list(fives), list(pieces), _joined(hard)
    for word in sorted(said, key=lambda word: word.at_ms):
        if word.answer == "not one thing":
            fives, pieces = _without(fives, word), _without(pieces, word)
        elif word.answer == "hard":
            hard = _joined([*hard, Hard(word.start_ms, word.end_ms, None)])
        elif word.answer == "easy":
            hard = _without(hard, word)
    return Told(tuple(sorted(fives)), tuple(sorted(pieces)), tuple(hard))


def _without(stretches: Iterable[S], word: Said) -> list[S]:
    return [s for s in stretches if s.end_ms <= word.start_ms or s.start_ms >= word.end_ms]


def _joined(stretches: Iterable[Hard]) -> list[Hard]:
    """Those that overlap are one, and it has the fact of the longest."""

    groups: list[list[Hard]] = []
    for part in sorted(stretches, key=lambda part: part[:2]):
        if groups and part.start_ms < max(other.end_ms for other in groups[-1]):
            groups[-1].append(part)
        else:
            groups.append([part])
    return [
        Hard(
            group[0].start_ms,
            max(part.end_ms for part in group),
            max(group, key=lambda p: (p.fact is not None, p.end_ms - p.start_ms)).fact,
        )
        for group in groups
    ]


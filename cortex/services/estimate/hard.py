"""What is hard going: what can be pointed at, and what somebody said.

Hands, pulse and face do not tell it, so nothing here estimates it. An error that does not go
away can be pointed at, and so can attempts that fail. And there is a person's own word. It
holds for two hours: within them, what comes after "hard" is hard again in 44 of 100 answers,
and the day after in 30, where chance would make it 25. It is quoted, and never turned into a
value.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import ClassVar, Literal, NamedTuple

from cortex.services.presentation.words import MINUTE_MS, count, duration

FRESH = 2 * 60.0
"""So long after the last look that saw it, something is still hard going."""
HOLDS_MS = 2 * 60 * 60_000


# -- what can be pointed at ---------------------------------------------------


@dataclass(frozen=True, slots=True)
class SameError:
    """They have worked with one error in sight for so long."""

    kind: ClassVar[str] = "same error"
    minutes: int

    @property
    def number(self) -> int:
        return self.minutes

    @property
    def worth_a_line(self) -> bool:
        return self.minutes >= 15


@dataclass(frozen=True, slots=True)
class FailedAttempts:
    """So many attempts at one problem were judged wrong."""

    kind: ClassVar[str] = "failed attempts"
    count: int

    @property
    def number(self) -> int:
        return self.count

    @property
    def worth_a_line(self) -> bool:
        return self.count >= 3


Fact = SameError | FailedAttempts


def fact_of(kind: str, number: int) -> Fact:
    return SameError(number) if kind == SameError.kind else FailedAttempts(number)


def called(fact: Fact) -> str:
    """"the same error", for a stretch with its times beside it: they say how long that was. How
    often somebody has tried they do not: "four failed attempts"."""

    return "the same error" if isinstance(fact, SameError) else count(fact.count, "failed attempt")


def words(fact: Fact) -> str:
    """The same by itself: "the same error for twenty-seven minutes"."""

    if isinstance(fact, SameError):
        return f"{called(fact)} for {duration(fact.minutes * MINUTE_MS)}"
    return called(fact)


@dataclass(frozen=True, slots=True)
class Sign:
    """Something is hard going, from when until the last look that saw it."""

    start: float
    end: float
    fact: Fact
    """All there is to say of it now."""
    before: int = 0
    """So much of that was before the last break, and does not belong to this stretch."""

    @classmethod
    def begins(cls, since: float, began: float | None, at: float, fact: Fact) -> Sign:
        """``since`` is when the thing itself began, and ``began`` when they did after the
        last break, if anybody was there since."""

        start = min(at, at if began is None else max(since, began))
        return cls(start, at, fact, fact.number if start - since > FRESH else 0)

    def goes_on(self, at: float, fact: Fact) -> Sign:
        """Seen again. Whoever counts may have begun anew meanwhile, and that takes nothing
        away from what there was."""

        return replace(self, end=at, fact=max(self.fact, fact, key=lambda fact: fact.number))

    @property
    def own(self) -> Fact:
        """What is true of this stretch alone."""

        return fact_of(self.fact.kind, self.fact.number - self.before)

    @property
    def is_told(self) -> bool:
        """It is worth a line under the day, and has lasted at all."""

        return self.own.worth_a_line and self.end > self.start


# -- what somebody said -------------------------------------------------------

Answer = Literal["hard", "usual", "easy", "not one thing"]


class Said(NamedTuple):
    """What the person said about a stretch of time, and when."""

    start_ms: int
    end_ms: int
    answer: Answer
    at_ms: int


def their_word(said: Iterable[Said], now_ms: int) -> Said | None:
    """That it is hard going, if they said so and it still holds.

    It holds for two hours after the time it was about, or until they say something else
    about that time or a later one.
    """

    about_it = [word for word in said if word.answer != "not one thing"]
    about_it.sort(key=lambda word: (word.end_ms, word.at_ms))
    if not about_it or about_it[-1].answer != "hard":
        return None
    last = about_it[-1]
    return last if abs(now_ms - last.end_ms) < HOLDS_MS else None

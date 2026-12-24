"""What went to Claude, for whoever writes it down and whoever shows it.

Somebody who lets Claude go ahead has not read what goes. They can read it afterwards, so it has to
stand here before it leaves. If nobody can write it down, it does not leave.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Protocol

ANSWERED: Final = "answered"
LATE: Final = "late"
UNKNOWN: Final = "unknown"


@dataclass(frozen=True, slots=True)
class Question:
    """What is about to leave."""

    rule: str
    """What had noticed something. Empty: somebody asks of themselves."""
    receiver: str
    model: str
    """Its name for a person."""
    words: str = field(repr=False)
    """All that it says about the person and their work."""
    read: bool
    """Somebody has read these words, and has sent them."""


@dataclass(frozen=True, slots=True)
class Went:
    """One that has gone."""

    id: str
    at: int
    """Unix milliseconds."""
    question: Question
    came: str = ""
    """What came of it: :data:`ANSWERED`; :data:`LATE`, if nobody waited for the answer any more; or
    in a word why there was none, as ``PlannerError`` says it. Empty while it is on its way.
    :data:`UNKNOWN` if Cortex ended before anybody knew: then it may never have left."""
    answer: str = field(default="", repr=False)
    """What Claude wrote, in the words that a card has for it."""
    micros: int = 0
    """What it has cost."""
    at_most: bool = False
    """Nobody can say what that was. It is the most that it can have been."""


class Book(Protocol):
    """Where it is written down, and stays for a week."""

    async def goes(self, question: Question, micros: int) -> str:
        """Write it down, so firmly that it stands there after a power cut. Returns its name. Raises
        if it cannot be written, and then it must not go."""

    async def ends(
        self, name: str, came: str, *, answer: str = "", micros: int = 0, at_most: bool = False
    ) -> bool:
        """Say what came of it. ``came`` may be empty: it goes once more. ``False`` if it does not
        stand there any more, because somebody has had all of it forgotten."""

    async def stays(self, name: str) -> None:
        """It has not gone after all, so nothing of it is kept."""


__all__ = ["ANSWERED", "LATE", "UNKNOWN", "Book", "Question", "Went"]

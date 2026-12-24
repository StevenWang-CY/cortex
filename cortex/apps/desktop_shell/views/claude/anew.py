"""A request that is shown a second time: what of it somebody has read already."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Final

from cortex.services.presentation.words import count, sentence

THE_SAME: Final = "The same words as before."


@dataclass(frozen=True, slots=True)
class Anew:
    """How the words differ from those before."""

    new: frozenset[int]
    """The lines that were not there, by their number from 0."""
    gone: int
    """So many are not there any more."""

    @property
    def line(self) -> str:
        """Whoever has read it once need not read it all again."""

        if not self.new and not self.gone:
            return THE_SAME
        gone = f"{count(self.gone, 'line')} {'is' if self.gone == 1 else 'are'} gone"
        if not self.new:
            return f"{sentence(gone)} The others are as you have read them."
        one = len(self.new) == 1
        new = f"{count(len(self.new), 'line')} {'is new and stands' if one else 'are new and stand'} out"
        return sentence(f"{new}, and {gone}" if self.gone else new)


def compare(before: str, now: str) -> Anew:
    old, lines = before.split("\n"), now.split("\n")
    new: set[int] = set()
    gone = 0
    for _, begin, end, first, last in _differences(old, lines):
        new.update(range(first, last))
        gone += max(0, (end - begin) - (last - first))
    return Anew(frozenset(new), gone)


def _differences(old: list[str], lines: list[str]) -> list[tuple[str, int, int, int, int]]:
    # Left to itself it takes a line that comes often, such as an empty one, for a new one.
    matcher = SequenceMatcher(None, old, lines, autojunk=False)
    return [one for one in matcher.get_opcodes() if one[0] != "equal"]


__all__ = ["THE_SAME", "Anew", "compare"]

"""Chance, written down.

A simulated run asks one object for every decision it leaves to luck: which
message arrives next, whether the machine crashes here, how long it sleeps.
Each answer is a small whole number and the tape remembers it, so a run *is*
its list of answers. Replaying the list replays the run. Making the list
shorter, or its numbers smaller, makes the run simpler.

By convention zero is the uneventful answer: deliver the oldest message, do
not crash, do not sleep. A tape of zeros is a perfect day, and shrinking a
failure towards zeros strips away every event that did not matter.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

_CHANCE_STEPS = 1000


class Tape:
    """The single source of luck for one run."""

    __slots__ = ("_replay", "_rng", "drawn")

    def __init__(self, seed: int | None = None, replay: Sequence[int] = ()) -> None:
        self._rng = None if seed is None else random.Random(seed)
        self._replay = tuple(replay)
        self.drawn: list[int] = []

    def draw(self, bound: int) -> int:
        """Return a whole number in ``0 <= n < bound``; zero is the calm answer."""

        if bound < 1:
            raise ValueError("bound must be at least 1")
        position = len(self.drawn)
        if position < len(self._replay):
            value = min(self._replay[position], bound - 1)
        elif self._rng is None:
            value = 0
        else:
            value = self._rng.randrange(bound)
        self.drawn.append(value)
        return value

    def chance(self, probability: float) -> bool:
        """Return true with the given probability. A zero draw is always false."""

        if not 0 <= probability <= 1:
            raise ValueError("probability must be between 0 and 1")
        if probability == 0:
            return False
        return self.draw(_CHANCE_STEPS) >= _CHANCE_STEPS - round(probability * _CHANCE_STEPS)

    def pick(self, options: Sequence[T]) -> T:
        """Choose one option. Put the calmest first."""

        return options[self.draw(len(options))]


def shorten(
    drawn: Sequence[int],
    still_fails: Callable[[Sequence[int]], bool],
    *,
    seconds: float = 20.0,
) -> list[int]:
    """Find a simpler tape that still fails.

    Three passes repeat until none helps or the time is up: drop runs of draws,
    set runs of draws to zero, then lower single draws. Because zero is always
    the calm answer, whatever survives is needed for the failure.
    """

    best = _without_trailing_calm(drawn)
    deadline = time.perf_counter() + seconds
    tried: set[tuple[int, ...]] = set()

    def out_of_time() -> bool:
        return time.perf_counter() > deadline

    def attempt(candidate: list[int]) -> bool:
        nonlocal best
        shape = tuple(candidate)
        if shape in tried or candidate == best or out_of_time():
            return False
        tried.add(shape)
        if not still_fails(candidate):
            return False
        best = _without_trailing_calm(candidate)
        return True

    improved = True
    while improved and not out_of_time():
        improved = False
        for size in (128, 64, 32, 16, 8, 4, 2, 1):
            start = 0
            while start < len(best) and not out_of_time():
                if attempt(best[:start] + best[start + size :]):
                    improved = True
                    continue
                window = best[start : start + size]
                if any(window) and attempt(best[:start] + [0] * len(window) + best[start + size :]):
                    improved = True
                start += size
        for index in range(len(best)):
            if index >= len(best):
                break
            low, high = 0, best[index]
            while low < high and not out_of_time():
                middle = (low + high) // 2
                if attempt([*best[:index], middle, *best[index + 1 :]]):
                    improved = True
                    if index >= len(best):
                        break
                    high = middle
                else:
                    low = middle + 1
    return best


def _without_trailing_calm(drawn: Sequence[int]) -> list[int]:
    """Drop trailing zeros: an exhausted tape already answers zero."""

    end = len(drawn)
    while end and drawn[end - 1] == 0:
        end -= 1
    return list(drawn[:end])

"""A Mac that is played, and somebody at it who types, clicks and goes away."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Iterator

from cortex.application.clock import FakeClock
from cortex.libs.ports.mac import Mac, Opens
from cortex.libs.utils.hardware import Computer

SECOND = 1_000_000_000
CODE, CHROME, EDGE = "com.microsoft.VSCode", "com.google.Chrome", "com.microsoft.edgemac"
KEYNOTE, TERMINAL, ZOOM = "com.apple.iWork.Keynote", "com.apple.Terminal", "us.zoom.xos"


def the_computer() -> Computer:
    """What macOS says that it is. To ask the real one takes a program and a fifth of a second."""

    return Computer("Mac Studio", "Apple M2 Max")


class PlayedMac(Mac):
    """Counts like macOS: from the last touch on, and not while it sleeps."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.front = CODE
        self.locked = False
        self.on_a_call = False
        self.listening: frozenset[str] | None = frozenset()
        """What else listens to a microphone. ``None``: something does, and nobody can tell what."""
        self.others: dict[str, tuple[str, Opens]] = {}
        """What programs say of themselves, by the names macOS has for them."""
        self.mirrored = False
        self.plays = False
        """The program in front keeps the display awake."""
        self.kept_awake = False
        """Something else does, like ``caffeinate``."""
        self.covered = False
        self.tells = True
        """Whether it can say when it was touched."""
        self.asked: Counter[str] = Counter()
        """How often each question was put to it."""
        self._hands = self._pointer = clock.monotonic_ns()
        self._to_come: Iterator[int] = iter(())
        self._next: int | None = None

    # -- what somebody does ----------------------------------------------

    def is_typed_on(self) -> None:
        """A key, a click or a turn of the wheel."""

        self._hands = self.clock.monotonic_ns()

    def is_bumped(self) -> None:
        """The pointer moves, and nothing else."""

        self._pointer = self.clock.monotonic_ns()

    def was_left(self, seconds: float) -> None:
        """Nobody has touched it for so long."""

        self._next = None
        self._hands = self._pointer = self.clock.monotonic_ns() - int(seconds * SECOND)

    def is_written_on(self, words_a_minute: float, seed: int = 1) -> None:
        """From now on somebody writes at this pace, and nobody has to wake up for it."""

        self.is_used_at(keys(words_a_minute, seed))

    def is_used_at(self, seconds: Iterable[float]) -> None:
        """The same, with a key at each of these seconds from now on."""

        begun = self.clock.monotonic_ns()
        self._to_come = (begun + round(at * SECOND) for at in seconds)
        self._next = next(self._to_come, None)

    def wait(self, seconds: float) -> None:
        self.clock.advance(wall_ms=round(seconds * 1000), monotonic_ns=round(seconds * SECOND))

    # -- what it answers -------------------------------------------------

    def since_input(self) -> float | None:
        self.asked["since_input"] += 1
        return self._since(max(self._last_key(), self._pointer))

    def since_hands(self) -> float | None:
        self.asked["since_hands"] += 1
        return self._since(self._last_key())

    def in_use(self) -> bool:
        self.asked["in_use"] += 1
        return not self.locked

    def in_front(self) -> str:
        self.asked["in_front"] += 1
        return self.front

    def listeners(self) -> frozenset[str] | None:
        self.asked["listeners"] += 1
        return frozenset({ZOOM}) if self.on_a_call else self.listening

    def something_plays(self) -> bool:
        self.asked["something_plays"] += 1
        return self.plays or self.kept_awake

    def front_plays(self) -> bool:
        self.asked["front_plays"] += 1
        return self.plays

    def others_see_it(self) -> bool:
        self.asked["others_see_it"] += 1
        return self.mirrored

    def is_covered(self) -> bool:
        self.asked["is_covered"] += 1
        return self.covered

    def about(self, program: str) -> tuple[str, Opens]:
        self.asked[f"about {program}"] += 1
        return self.others.get(program, ("", "neither"))

    def _last_key(self) -> int:
        while self._next is not None and self._next <= self.clock.monotonic_ns():
            self._hands, self._next = self._next, next(self._to_come, None)
        return self._hands

    def _since(self, then: int) -> float | None:
        return (self.clock.monotonic_ns() - then) / SECOND if self.tells else None


def keys(words_a_minute: float, seed: int = 1) -> Iterator[float]:
    """The seconds at which somebody presses a key who writes at this pace.

    The pauses differ as those of real hands do, and after some words comes a thought.
    """

    dice = random.Random(seed)
    usual, at = 60 / (words_a_minute * 5), 0.0
    while True:
        # The mean of such numbers is 1.107 times the one in the middle.
        at += usual * dice.lognormvariate(0, 0.45) / 1.107
        if dice.random() < 0.02:
            at += dice.uniform(0.5, 2.0)
        yield at


__all__ = [
    "CHROME", "CODE", "EDGE", "KEYNOTE", "TERMINAL", "ZOOM", "PlayedMac", "keys", "the_computer",
]  # fmt: skip

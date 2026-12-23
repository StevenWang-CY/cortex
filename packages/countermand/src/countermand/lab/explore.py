"""Run a story many times and keep the shortest way it goes wrong."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Container, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from countermand.lab.tape import Tape, shorten
from countermand.lab.world import Broken, Note, World


@dataclass(frozen=True, slots=True)
class Move:
    """Something that could happen next."""

    label: str
    act: Callable[[], None]
    weight: int = 1


class Story(Protocol):
    """What a simulation has to provide."""

    world: World

    def moves(self) -> Sequence[Move]:
        """List what could happen next, the calmest first. Empty ends the run."""

    def check(self) -> None:
        """Raise ``Broken`` when a promise that must always hold does not."""

    def finish(self) -> None:
        """Heal the world, let it come to rest, and check the final promises."""


@dataclass(frozen=True, slots=True)
class Failure:
    """A run that broke a promise, in its shortest known form."""

    promise: str
    detail: str
    seed: int
    tape: tuple[int, ...]
    notes: tuple[Note, ...]


@dataclass(slots=True)
class Findings:
    """What a search saw."""

    runs: int = 0
    broken: Counter[str] = field(default_factory=Counter)
    failures: dict[str, Failure] = field(default_factory=dict)
    seconds: float = 0.0

    @property
    def held(self) -> bool:
        return not self.broken


def play(story: Story, *, steps: int) -> Broken | None:
    """Play one story to the end. Return the broken promise, if any."""

    tape = story.world.tape
    try:
        for _ in range(steps):
            moves = story.moves()
            if not moves:
                break
            _choose(tape, moves).act()
            story.check()
        story.finish()
        story.check()
    except Broken as broken:
        return broken
    return None


def explore(
    tell: Callable[[Tape], Story],
    *,
    seeds: range | int,
    steps: int = 60,
    seconds: float | None = None,
    simplify: bool = True,
    until: Container[str] = (),
) -> Findings:
    """Tell the story once per seed; keep one shortened failure per promise.

    Stops early after ``seconds``, or once one of the promises in ``until`` is
    broken, which is all one wants to know about a mistake planted on purpose.
    """

    findings = Findings()
    started = time.perf_counter()
    for seed in range(seeds) if isinstance(seeds, int) else seeds:
        if seconds is not None and time.perf_counter() - started > seconds:
            break
        findings.runs += 1
        story = tell(Tape(seed))
        broken = play(story, steps=steps)
        if broken is None:
            continue
        findings.broken[broken.promise] += 1
        if broken.promise not in findings.failures:
            findings.failures[broken.promise] = _shortest(
                tell, broken, seed, story, steps, simplify
            )
        if broken.promise in until:
            break
    findings.seconds = time.perf_counter() - started
    return findings


def replay(
    tell: Callable[[Tape], Story], tape: Sequence[int], *, steps: int = 60
) -> Failure | None:
    """Play one recorded tape again."""

    story = tell(Tape(replay=tape))
    broken = play(story, steps=steps)
    if broken is None:
        return None
    return Failure(broken.promise, broken.detail, -1, tuple(tape), tuple(story.world.notes))


def _choose(tape: Tape, moves: Sequence[Move]) -> Move:
    ticket = tape.draw(sum(move.weight for move in moves))
    for move in moves:
        if ticket < move.weight:
            return move
        ticket -= move.weight
    raise AssertionError("weights do not add up")


def _shortest(
    tell: Callable[[Tape], Story],
    broken: Broken,
    seed: int,
    story: Story,
    steps: int,
    simplify: bool,
) -> Failure:
    tape: Sequence[int] = tuple(story.world.tape.drawn)
    if simplify:

        def still_fails(candidate: Sequence[int]) -> bool:
            again = play(tell(Tape(replay=candidate)), steps=steps)
            return again is not None and again.promise == broken.promise

        tape = shorten(tape, still_fails)
        story = tell(Tape(replay=tape))
        broken = play(story, steps=steps) or broken
    return Failure(broken.promise, broken.detail, seed, tuple(tape), tuple(story.world.notes))

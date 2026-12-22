"""One change to the workspace, through every kind of misfortune.

The daemon's own coordinator proposes, is authorized, dispatches, crashes and
recovers. A browser and an editor carry out what reaches them, in whatever
order it does. However it goes, what the daemon says must be what a person
would find on the screen.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest
from countermand import Entry, Journal, Nothing, Phase
from countermand.lab import Findings, Weather, explore

from cortex.tests.simulation.interventions import InterventionStory

ONE_CONNECTION = Weather(crash=0.03)
"""What a WebSocket gives: in order, but a dropped connection takes with it
whatever was on its way."""

NO_PROMISES = Weather(ordered=False, duplicate=0.15, lose=0.1, crash=0.03)
"""Late, twice, never, in any order. The protocol must not lean on the network."""


def _look(weather: Weather, seeds: range, seconds: float | None = None) -> Findings:
    return explore(
        lambda tape: InterventionStory(tape, weather), seeds=seeds, steps=40, seconds=seconds
    )


def _tell(findings: Findings) -> str:
    lines = []
    for failure in findings.failures.values():
        lines.append(f"{failure.promise}: {failure.detail} (seed {failure.seed})")
        lines += [f"  {n.at:>9} {n.who:>6} {n.kind:<6} {n.text}" for n in failure.notes]
    return "\n".join(lines)


@pytest.mark.parametrize("weather", [ONE_CONNECTION, NO_PROMISES], ids=["one connection", "wild"])
@pytest.mark.parametrize("part", range(3))
def test_what_it_says_is_what_there_is(weather: Weather, part: int) -> None:
    findings = _look(weather, range(part * 150, part * 150 + 150))
    assert findings.held, _tell(findings)


@pytest.mark.skipif(
    "CORTEX_SIMULATION_SECONDS" not in os.environ, reason="only when asked to look further"
)
def test_new_ground() -> None:
    first = int(time.time()) * 1_000
    findings = _look(
        NO_PROMISES, range(first, first + 10_000_000), float(os.environ["CORTEX_SIMULATION_SECONDS"])
    )
    print(f"{findings.runs} runs from seed {first}")
    assert findings.held, _tell(findings)


def _an_early_undo_is_forgotten() -> Any:
    """What Cortex did until 0.6: nothing to undo yet, so nothing to remember."""

    real = Journal.recall

    def recall(self: Journal, step: str, *rest: Any) -> Any:
        if self.get(step) is None:
            grant, digest, expires_at, _ = rest
            return Nothing(Entry(step, grant, digest, Phase.VOID, expires_at))
        return real(self, step, *rest)

    return patch.object(Journal, "recall", recall)


def _an_undone_step_is_forgotten_at_once() -> Any:
    """What Cortex did until 0.6: the undo is acknowledged, so clean up."""

    def settle(self: Journal, step: str, now: int) -> None:
        self._entries.pop(step, None)

    return patch.object(Journal, "settle", settle)


def _done_twice_if_asked_twice() -> Any:
    """Look only at the permission, not at what was already done with it."""

    from countermand import Go

    def admit(self: Journal, *_: Any) -> Any:
        return Go()

    return patch.object(Journal, "admit", admit)


PLANTED: dict[str, tuple[Callable[[], Any], set[str]]] = {
    "an undo that comes first is forgotten": (
        _an_early_undo_is_forgotten, {"undone means gone", "made at most once"},
    ),
    "an undone step is forgotten at once": (
        _an_undone_step_is_forgotten_at_once, {"made at most once", "undone means gone"},
    ),
    "done twice if asked twice": (_done_twice_if_asked_twice, {"made at most once"}),
}


@pytest.mark.parametrize("mistake", PLANTED)
def test_a_planted_mistake_is_found(mistake: str) -> None:
    plant, promises = PLANTED[mistake]
    with plant():
        findings = explore(
            lambda tape: InterventionStory(tape, NO_PROMISES),
            seeds=5_000, steps=40, simplify=False, until=promises,
        )
    assert promises & set(findings.broken), f"{findings.runs} runs, and nobody noticed"

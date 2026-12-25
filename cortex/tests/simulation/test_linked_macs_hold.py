"""Hours in the life of two and three linked Macs, hundreds of times over.

Each run is one seed: the same seed always tells the same story. When a promise
breaks, the shortest story that breaks it is printed, step by step.

``CORTEX_SIMULATION_SECONDS=600 pytest cortex/tests/simulation`` looks further,
at seeds nobody has tried before.
"""

from __future__ import annotations

import os
import time

import pytest
from countermand.lab import Findings, Weather, explore

from cortex.tests.simulation.macs import LinkStory
from cortex.tests.simulation.mistakes import FOUND_BY_A_SCENE, FOUND_BY_LUCK

EVERY_PULL_REQUEST = 120
"""Runs per case. Enough to walk most paths, and done in seconds."""


def _look(macs: int, seeds: range, seconds: float | None = None) -> Findings:
    return explore(
        lambda tape: LinkStory(tape, Weather(crash=0.02), macs=macs),
        seeds=seeds, steps=150, seconds=seconds,
    )


def _tell(findings: Findings) -> str:
    lines = []
    for failure in findings.failures.values():
        lines.append(f"{failure.promise}: {failure.detail} (seed {failure.seed})")
        lines += [f"  {n.at:>9} {n.who:>6} {n.kind:<6} {n.text}" for n in failure.notes]
    return "\n".join(lines)


@pytest.mark.parametrize("macs", [2, 3])
@pytest.mark.parametrize("part", range(3))
def test_promises_hold_whatever_happens(macs: int, part: int) -> None:
    first = part * EVERY_PULL_REQUEST // 3
    findings = _look(macs, range(first, first + EVERY_PULL_REQUEST // 3))
    assert findings.held, _tell(findings)


@pytest.mark.skipif(
    "CORTEX_SIMULATION_SECONDS" not in os.environ, reason="only when asked to look further"
)
@pytest.mark.parametrize("macs", [2, 3, 4])
def test_new_ground(macs: int) -> None:
    first = int(time.time()) * 1_000
    seconds = float(os.environ["CORTEX_SIMULATION_SECONDS"]) / 3
    findings = _look(macs, range(first, first + 10_000_000), seconds)
    print(f"{macs} Macs: {findings.runs} runs from seed {first}")
    assert findings.held, _tell(findings)


@pytest.mark.parametrize("mistake", FOUND_BY_LUCK)
def test_a_planted_mistake_is_found(mistake: str) -> None:
    """A simulation that cannot find a known mistake says nothing by passing."""

    plant, promises = FOUND_BY_LUCK[mistake]
    with plant():
        findings = explore(
            lambda tape: LinkStory(tape, Weather(crash=0.02), macs=2),
            seeds=2_000, steps=150, simplify=False, until=promises,
        )
    assert promises & set(findings.broken), f"{findings.runs} runs, and nobody noticed"


@pytest.mark.parametrize("mistake", FOUND_BY_A_SCENE)
def test_a_planted_mistake_spoils_its_scene(mistake: str) -> None:
    plant, scene = FOUND_BY_A_SCENE[mistake]
    with plant(), pytest.raises(AssertionError):
        scene()

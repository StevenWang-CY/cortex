"""After every single event, the card says what a person would find on the screen.

The story is told in ``trouble.py``: the daemon's own coordinator, a browser and an
editor, a connection that keeps no promises, and a person who uses what was opened and
changes their mind. Looked at here is only what the card says about it, which follows
from the journal and from nothing else.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from countermand.lab import Broken, Findings, Weather, explore

from cortex.libs.schemas.views import StepView
from cortex.services.intervention_engine import records
from cortex.services.presentation import story
from cortex.services.presentation.story import Program, read_story
from cortex.services.presentation.suggestion import tell
from cortex.services.presentation.words import Calendar
from cortex.tests.simulation.trouble import Troubled

NO_PROMISES = Weather(ordered=False, duplicate=0.15, lose=0.1, crash=0.03)
TRUE = "the card is true"
SOMEWHERE = Calendar(ZoneInfo("Europe/Berlin"))


class Watched(Troubled):
    """Reads the card after everything that happens."""

    def check(self) -> None:
        super().check()
        known = self.known()
        if known is None:
            return
        there = [
            Program(surface.name, end)
            for end, surface in self.surfaces.items()
            if end not in self.stale
        ]
        now = self.clock.unix_ms()
        card = tell(read_story(None, known, there, now), now, SOMEWHERE, rev=1)
        for step in card.steps:
            if wrong := self._wrong(step, being_taken_back=known.active_restore is not None):
                raise Broken(TRUE, f"{card.title!r} says {step.id} is {step.state}, but {wrong}")

    def _wrong(self, step: StepView, *, being_taken_back: bool) -> str:
        made = any(surface.made[step.id] for surface in self.surfaces.values())
        there = [t for s in self.surfaces.values() for t in s.screen if t.step == step.id]
        ours = [thing for thing in there if not thing.changed and not thing.spared]
        if step.state in ("undone", "failed") and ours:
            return "it stands"
        if step.state in ("done", "yours") and not made:
            return "nobody has made it"
        # While it is being taken back, the report of that may still be on its way.
        if step.state == "done" and not (there or self.closed or being_taken_back):
            return "it is gone"
        return ""


@pytest.fixture(autouse=True)
def _quiet() -> Iterator[None]:
    logging.disable(logging.WARNING)
    yield
    logging.disable(logging.NOTSET)


def _look(seeds: range, *, simplify: bool = True) -> Findings:
    return explore(
        lambda tape: Watched(tape, NO_PROMISES),
        seeds=seeds, steps=40, until={TRUE}, simplify=simplify,
    )


@pytest.mark.parametrize("part", range(2))
def test_the_card_says_what_there_is(part: int) -> None:
    findings = _look(range(part * 60, part * 60 + 60))
    assert findings.held, [(f.promise, f.detail, f.seed) for f in findings.failures.values()]


def _silence_means_nothing_was_done() -> Any:
    """Nobody has reported it, so call it failed."""

    careless = SimpleNamespace(
        handed_out=records.handed_out, may_stand=lambda transaction: frozenset()
    )
    return patch.object(story, "records", careless)


def _one_answer_ends_it_all() -> Any:
    """One step was reported as taken back, so call all of them gone."""

    real = story.balance

    def balance(history: Any) -> Any:
        reports = tuple(history)
        return real(()) if any(report.to != reports[0].to for report in reports) else real(reports)

    return patch.object(story, "balance", balance)


@pytest.mark.parametrize("plant", [_silence_means_nothing_was_done, _one_answer_ends_it_all])
def test_a_card_that_guesses_is_found_out(plant: Callable[[], Any]) -> None:
    with plant():
        findings = _look(range(500), simplify=False)
    assert TRUE in findings.broken, f"{findings.runs} runs, and nobody noticed"

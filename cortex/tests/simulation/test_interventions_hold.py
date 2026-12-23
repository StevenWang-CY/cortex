"""One change to the workspace, through every kind of misfortune.

The daemon's own coordinator proposes, is authorized, dispatches, crashes and
recovers. A browser and an editor carry out what reaches them, in whatever
order it does, and a person uses what was opened, or has it taken back.
Meanwhile somebody may set the clock. However it goes, what the daemon says must
be what a person would find on the screen, and when all of it is over and the
clock is right again, the next change goes through as if nothing had been.

``CORTEX_SIMULATION_SECONDS=600 pytest cortex/tests/simulation`` looks further,
at seeds nobody has tried before.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Container, Iterator, Sequence
from dataclasses import replace
from typing import Any
from unittest.mock import patch

import pytest
from countermand import participant
from countermand.coordinator import Act, State, Why
from countermand.journal import CLOSED, Change, Entry, Go, Journal, Kept, Phase
from countermand.lab import Broken, Findings, Move, Tape, Weather, explore
from countermand.participant import Made, Participant, Report, Stuck

from cortex.services.intervention_engine import transaction
from cortex.tests.simulation import interventions
from cortex.tests.simulation.interventions import (
    ACCEPTED,
    BELIEVED,
    ENDS,
    FORGOTTEN,
    GONE,
    HEARD,
    IN_USE,
    MADE_ONCE,
    NEW,
    PROMISES,
    THERE,
    CrashingStore,
    InterventionStory,
    Surface,
)

ONE_CONNECTION = Weather(crash=0.03)
"""What a WebSocket gives: in order, but a dropped connection takes with it
whatever was on its way."""

NO_PROMISES = Weather(ordered=False, duplicate=0.15, lose=0.1, crash=0.03)
"""Late, twice, never, in any order. The protocol must not lean on the network."""


MINUTE_MS = 60_000
HOUR_MS = 60 * MINUTE_MS


class OnAWrongClock(InterventionStory):
    """The same story while somebody sets the clock. And then one thing more."""

    wrong_by = 0
    """How far the clock is ahead of the truth."""

    def __init__(self, tape: Tape, weather: Weather) -> None:
        super().__init__(tape, weather)
        self.times_it_is_set = 3 if tape.chance(0.5) else 0

    def _propose(self) -> None:
        self._set_the_clock_by(self.world.tape.pick([0, HOUR_MS, -HOUR_MS]) - self.wrong_by)
        super()._propose()

    def moves(self) -> Sequence[Move]:
        moves = list(super().moves())
        if self.times_it_is_set:
            moves.append(Move("somebody sets the clock", self._set_the_clock, 3))
        return moves

    def _set_the_clock(self) -> None:
        self.times_it_is_set -= 1
        self._set_the_clock_by(self.world.tape.pick([-MINUTE_MS, MINUTE_MS, -HOUR_MS, HOUR_MS]))

    def _set_the_clock_by(self, milliseconds: int) -> None:
        self.world.note("clock", f"is set by {milliseconds // 1_000} s")
        self.wrong_by += milliseconds
        self.clock.jump_wall(milliseconds)
        if self.deadline:
            # The daemon does not wait for an answer by a clock that can be set.
            self.deadline = (self.deadline[0] + milliseconds, self.deadline[1])

    def finish(self) -> None:
        self.world.heal()
        self._deliver_everything()
        # By this clock every permission has ended, and everything can be forgotten.
        self._set_the_clock_by(10 * HOUR_MS)
        super().finish()
        self._advance(MINUTE_MS)
        for surface in self.surfaces.values():
            surface.made.clear()
        self.intervention_id = "int_afterwards"
        self._propose()
        self._deliver_everything()
        if self.state() != "applied":
            raise Broken(NEW, f"somebody agreed to it, and it is {self.state()}")


@pytest.fixture(autouse=True)
def _quiet() -> Iterator[None]:
    """The coordinator warns about every recovery, which is all that happens here."""

    logging.disable(logging.WARNING)
    yield
    logging.disable(logging.NOTSET)


def _look(
    weather: Weather,
    seeds: range,
    *,
    seconds: float | None = None,
    until: Container[str] = (),
    simplify: bool = True,
) -> Findings:
    return explore(
        lambda tape: OnAWrongClock(tape, weather),
        seeds=seeds, steps=40, seconds=seconds, until=until, simplify=simplify,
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
    findings = _look(weather, range(part * 200, part * 200 + 200))
    assert findings.held, _tell(findings)


@pytest.mark.skipif(
    "CORTEX_SIMULATION_SECONDS" not in os.environ, reason="only when asked to look further"
)
def test_new_ground() -> None:
    first = int(time.time()) * 1_000
    findings = _look(
        NO_PROMISES,
        range(first, first + 10_000_000),
        seconds=float(os.environ["CORTEX_SIMULATION_SECONDS"]),
    )
    print(f"{findings.runs} runs from seed {first}")
    assert findings.held, _tell(findings)


# -- mistakes, planted one at a time ------------------------------------------


def _an_early_undo_is_forgotten() -> Any:
    """Nothing to undo yet, so nothing to remember."""

    def void(self: Journal, go: Go, word: Any) -> Entry:
        asked = go.asked
        return Entry(asked.step, asked.grant, asked.digest, asked.ends, Phase.VOID, go.place, word=word)

    return patch.object(Journal, "void", void)


def _an_undone_step_is_forgotten_at_once() -> Any:
    """The undo is confirmed, so clean up, as if there had been nothing."""

    real = Journal.hear

    def hear(self: Journal, step: str, number: int) -> None:
        real(self, step, number)
        entry = self.get(step)
        if entry is not None and entry.heard and entry.phase in CLOSED - {Phase.LEFT}:
            self._put(replace(entry, place=replace(entry.place, at=-1)))
            self._write(Change(self.epoch, 0, drop=(step,)))

    return patch.object(Journal, "hear", hear)


def _what_is_forgotten_is_told_by_its_end() -> Any:
    """Whatever ends before the latest thing that was forgotten must be older."""

    real = Kept.after

    def after(self: Kept, change: Change) -> Kept:
        ends = [entry.ends for entry in self.entries if entry.step in change.drop]
        kept = real(self, change)
        return replace(kept, over=(), forgotten=max([self.forgotten, *ends]))

    return patch.object(Kept, "after", after)


def _the_command_says_how_to_undo() -> Any:
    """Use the inverse the coordinator sends, instead of what was written down."""

    receive, undo = Surface.receive, Surface.undo

    def note_the_command(self: Surface, kind: str, body: Any) -> None:
        self.says_how = kind != "undo" or any(a.inverse_payload_json != "{}" for a in body.actions)
        receive(self, kind, body)

    def follow_the_command(self: Surface, inverse: Any, asked: bool) -> Any:
        if not self.says_how:
            return Stuck("no_inverse", "The command does not say how")
        return undo(self, inverse, asked)

    return patch.multiple(Surface, receive=note_the_command, undo=follow_the_command)


def _the_report_is_a_second_write() -> Any:
    """Write down what happened, then queue the report about it."""

    real = Journal._put

    def put(self: Journal, entry: Entry) -> Entry:
        before = self.get(entry.step)
        if entry.word is not None and (before is None or before.phase is not entry.phase):
            real(self, replace(entry, word=None, heard=False))
        return real(self, entry)

    return patch.object(Journal, "_put", put)


def _any_answer_confirms_the_latest_report() -> Any:
    """Match an answer by its command alone, whatever it says."""

    def confirmed(state: Any, entries: Any) -> list[tuple[str, int]]:
        return [
            (entry.step, entry.said)
            for entry in entries
            if entry.word is not None and entry.word.to == state["authorization_id"]
        ]

    return patch.object(interventions, "confirmed", confirmed)


def _an_automatic_undo_counts_as_asked_for() -> Any:
    """Take back whatever is still where Cortex put it."""

    real = Surface.undo

    def undo(self: Surface, inverse: Any, asked: bool) -> Any:
        return real(self, inverse, True)

    return patch.object(Surface, "undo", undo)


def _a_word_holds_for_ever() -> Any:
    """They have asked for it, whenever that was."""

    return patch.object(participant, "word_holds", lambda since, now: True)


def _a_word_is_worth_nothing() -> Any:
    """Whatever is in use stays, whoever has asked."""

    return patch.object(participant, "word_holds", lambda since, now: False)


def _done_again_if_asked_again() -> Any:
    """Look only at the permission, not at what was already done with it."""

    real = Journal.admit

    def admit(self: Journal, asked: Any, *rest: Any, **more: Any) -> Any:
        others = tuple(entry for entry in self if entry.step != asked.step)
        self._kept = replace(self._kept, entries=others)
        return real(self, asked, *rest, **more)

    return patch.object(Journal, "admit", admit)


def _whatever_was_begun_counts_as_made() -> Any:
    """Do not look after a crash. It was begun, so it must be there."""

    def settle(self: Participant, entry: Entry) -> Entry:
        made, since = Made("Opened", None), self._host.clock()
        report = Report(entry.grant, None, entry, made, entry.said + 1, since)
        return self._journal.finish(entry.step, self._word(report))

    return patch.object(Participant, "_settle", settle)


def _every_undo_is_worded_alike() -> Any:
    """Answer to the person, although it was the coordinator that gave up."""

    real = interventions.word_receipt

    def word_receipt(report: Report, **rest: Any) -> Any:
        return real(replace(report, why=report.why and "user_undo"), **rest)

    return patch.object(interventions, "word_receipt", word_receipt)


def _kept_means_nothing_to_a_surface() -> Any:
    """Go on waiting for the undo of a change that is kept for good."""

    return patch.object(interventions, "released", lambda state, entries: [])


def _a_restart_takes_back_what_stands() -> Any:
    """The daemon begins anew, so the workspace has to as well."""

    real = transaction.settle

    def settle(state: str, why: Why, **rest: Any) -> Act:
        if state == State.APPLIED and why is Why.STOPPING:
            return Act.UNDO
        return real(state, why, **rest)

    return patch.object(transaction, "settle", settle)


def _nothing_is_written_firmly() -> Any:
    """Trust that whatever the process has written will be there after a power cut."""

    real = CrashingStore.commit

    async def commit(self: CrashingStore, changed: Any, forgotten: Any = (), **_: bool) -> None:
        await real(self, changed, forgotten)

    return patch.object(CrashingStore, "commit", commit)


IN_A_SURFACE: dict[str, tuple[Callable[[], Any], str]] = {
    "done again if asked again": (_done_again_if_asked_again, MADE_ONCE),
    "an undo that comes first is forgotten": (_an_early_undo_is_forgotten, GONE),
    "an undone step is forgotten at once": (_an_undone_step_is_forgotten_at_once, GONE),
    "what is forgotten is told by its end": (_what_is_forgotten_is_told_by_its_end, NEW),
    "whatever was begun counts as made": (_whatever_was_begun_counts_as_made, THERE),
    "the command says how to undo": (_the_command_says_how_to_undo, ENDS),
    "the report is a second write": (_the_report_is_a_second_write, HEARD),
    "any answer confirms the latest report": (_any_answer_confirms_the_latest_report, HEARD),
    "an automatic undo counts as asked for": (_an_automatic_undo_counts_as_asked_for, IN_USE),
    "a word holds for ever": (_a_word_holds_for_ever, IN_USE),
    "a word is worth nothing": (_a_word_is_worth_nothing, GONE),
    "every undo is worded alike": (_every_undo_is_worded_alike, BELIEVED),
    "kept means nothing to a surface": (_kept_means_nothing_to_a_surface, FORGOTTEN),
}
"""Each with a promise it breaks. The stories in ``contracts/participant`` find these too."""

PLANTED = {
    **IN_A_SURFACE,
    "a restart takes back what stands": (_a_restart_takes_back_what_stands, ACCEPTED),
    "nothing is written firmly": (_nothing_is_written_firmly, BELIEVED),
}


@pytest.mark.parametrize("mistake", PLANTED)
def test_a_planted_mistake_is_found(mistake: str) -> None:
    """A simulation that cannot find a known mistake says nothing by passing."""

    plant, promise = PLANTED[mistake]
    with plant():
        findings = _look(NO_PROMISES, range(5_000), until={promise}, simplify=False)
    assert promise in findings.broken, f"{findings.runs} runs, and nobody noticed"


def test_every_promise_can_be_broken() -> None:
    assert {promise for _, promise in PLANTED.values()} == set(PROMISES)

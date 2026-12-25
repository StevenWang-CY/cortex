"""Write down what the real coordinator and the real participants do, as steps of Undo.tla.

    python witness.py 200 Traces.tla            200 runs of the simulation, as a TLA+ module
                                                (and as Traces.json, to read or to draw)
    python witness.py 200 Traces.tla "mistake"  the same with one planted mistake

A step is recorded where something really changes: when the disk of a side
takes a write, or when something appears on or leaves the screen. Nothing in
the code under test is changed for it.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sys
from collections import Counter
from typing import Any

from countermand.journal import CLOSED, Phase
from countermand.lab import Tape, Weather, play
from countermand.participant import Stuck

from cortex.tests.simulation import interventions as I

NETWORK = Weather(ordered=False, duplicate=0.15, lose=0.1, crash=0.06)
BUSY_AFTER = {"HearDo", "Make", "Unmake"}


class Screen(list):  # type: ignore[type-arg]
    """A surface's screen, which tells when something appears or goes."""

    def __init__(self, tell: Any) -> None:
        super().__init__()
        self.tell = tell

    def append(self, thing: Any) -> None:
        super().append(thing)
        self.tell("Make")

    def remove(self, thing: Any) -> None:
        super().remove(thing)
        self.tell("Unmake")


class Disk:
    """The world as the desk's store sees it. A write is noticed before anybody can die of it."""

    def __init__(self, world: Any, written: Any) -> None:
        self.world, self.written = world, written

    def may_crash(self, who: str, where: str) -> None:
        if where == "after the write":
            self.written()
        self.world.may_crash(who, where)


class WatchedSurface(I.Surface):
    watcher: WatchedStory | None = None
    busy = False
    reversing = False

    def wake(self) -> None:
        super().wake()
        if self.watcher is not None and self.busy:
            self.watcher.say("Die", self.end)
        self.busy = self.reversing = False
        real = self.participant._reverse

        def reverse(entry: Any, asked: bool) -> Any:
            """Hearing an undo of something that may stand is a step of its own."""

            if self.watcher is None:
                return real(entry, asked)
            thing = self._thing(entry.inverse)
            if thing and not thing.changed and self._in_use(thing) and not asked:
                self.watcher.take_over(self.end)  # in use, and nobody has just asked: it is theirs
            if thing and not thing.changed and asked:
                self.watcher.give_back(self.end)  # unless they want it gone themselves
            self.watcher.say("HearUndo", self.end)
            self.busy = self.reversing = True
            outcome = real(entry, asked)
            if self.reversing and not isinstance(outcome, Stuck):
                self.watcher.say("Unmake", self.end)  # looked, and there was nothing to take
            self.reversing = False
            return outcome

        self.participant._reverse = reverse  # type: ignore[method-assign]

    def _keep(self, change: Any) -> None:
        new = change.put
        old = None if new is None else {e.step: e for e in self.kept.entries}.get(new.step)
        what = "nothing" if new is None else f"{new.step} {new.phase}"
        self.world.may_crash(self.end, f"before writing {what}")
        self.kept = self.kept.after(change)
        if self.watcher is not None:
            step = "Sweep" if change.drop else self._name(old, new)
            if step is not None:
                self.watcher.say(step, self.end)
        self.world.may_crash(self.end, f"after writing {what}")

    @staticmethod
    def _name(old: Any, new: Any) -> str | None:
        if new is None:
            return None
        if new.phase is Phase.LEFT and new.heard and old and old.phase not in CLOSED:
            return "HearKept"
        if new.heard and not (old and old.heard):
            return "HearGot"
        if old is None:
            return {Phase.BEGUN: "HearDo", Phase.VOID: "HearUndo"}.get(new.phase, "CannotMake")
        if new.word == old.word:
            return None  # a better inverse, known to nobody else
        if old.phase in CLOSED:
            return "HearUndo"
        if new.word.to != new.grant:
            return "RecordUndone"
        return "Finish" if new.phase is Phase.DONE else "Settle"


class WatchedStory(I.InterventionStory):
    def __init__(self, tape: Tape, weather: Weather) -> None:
        self.steps: list[dict[str, Any]] = []
        self.taken: set[str] = set()
        self.robbed: set[str] = set()
        self.doing: tuple[str, str] | None = None
        self.watching = self.late = self.person = False
        real, I.Surface = I.Surface, WatchedSurface  # type: ignore[misc]
        try:
            super().__init__(tape, weather)
        finally:
            I.Surface = real  # type: ignore[misc]
        assert self.deadline is not None
        self.ends = self.deadline[0]
        for end, surface in self.surfaces.items():
            surface.obstacles = 0  # Undo.tla leaves out undos that fail
            surface.screen = Screen(lambda what, end=end: self._seen(what, end))
            surface.watcher = self  # type: ignore[attr-defined]
        self.last, self.undo = "applying", ""
        self.store._world = Disk(self.world, self._written)  # type: ignore[assignment]
        self.watching = True

    def desk(self) -> str:
        transaction = I.drive(self.store.load()).transactions.get(self.intervention_id)
        return self.last if transaction is None else I.name_of(transaction.state)

    def say(self, step: str, end: str = "none") -> None:
        if not self.watching:
            return
        phases = {e: str(s.kept.entries[0].phase) if s.kept.entries else "none" for e, s in self.surfaces.items()}
        there = {e: self._whose(e, s) for e, s in self.surfaces.items()}
        heard = {e: any(entry.heard for entry in s.kept.entries) for e, s in self.surfaces.items()}
        state = {"desk": self.desk(), "phase": phases, "heard": heard, "there": there}
        self.steps.append({"do": step, "p": end, **state})
        if end in self.surfaces and step != "PersonTakesOver":
            self.surfaces[end].busy = step in BUSY_AFTER  # type: ignore[attr-defined]

    def _whose(self, end: str, surface: Any) -> str:
        """What the person took over stays theirs, unless Cortex took it from them."""

        if end in self.robbed or not (surface.screen or end in self.taken):
            return "no"
        return "theirs" if end in self.taken else "ours"

    def take_over(self, end: str) -> None:
        if end not in self.taken:
            self.taken.add(end)
            self.say("PersonTakesOver", end)

    def give_back(self, end: str) -> None:
        if end in self.taken:
            self.taken.discard(end)
            self.say("PersonAsksToo", end)

    def _seen(self, what: str, end: str) -> None:
        if self.person:
            return  # the person closed it; `_use` below says so
        self.surfaces[end].reversing = False  # type: ignore[attr-defined]
        if what == "Unmake" and end in self.taken:
            self.robbed.add(end)
        self.say(what, end)

    def _use(self, surface: Any, thing: Any) -> Any:
        real = super()._use(surface, thing)

        def act() -> None:
            self.person = True
            real()
            self.person = False
            if thing.changed or thing not in surface.screen:
                self.take_over(surface.end)

        return act

    def _written(self) -> None:
        """The desk has written something."""

        known = I.drive(self.store.load()).transactions.get(self.intervention_id)
        undo = known.active_restore.restore_id if known and known.active_restore else ""
        now, before, again = self.desk(), self.last, undo not in ("", self.undo)
        self.last, self.undo = now, undo
        if self.doing is not None:
            self.say(*self.doing)
            self.doing = None
        elif now != before or again:
            self.say({"kept": "Keep"}.get(now) or self._who_wants_it_back())

    def _who_wants_it_back(self) -> str:
        transaction = I.drive(self.store.load()).transactions[self.intervention_id]
        return "PersonUndoes" if transaction.active_restore.reason in I.ASKED_FOR else "GiveUp"

    def _receipt(self, end: str, batch: Any) -> None:
        phase = str(getattr(batch.receipts[0].phase, "value", batch.receipts[0].phase))
        self.doing = ("HearOutcome" if phase == "apply" else "HearUndone", end)
        try:
            super()._receipt(end, batch)
        finally:
            self.doing = None

    def _advance(self, milliseconds: int) -> None:
        if not self.late and self.clock.unix_ms() + milliseconds >= self.ends:
            self.late = True
            for end in self.surfaces:
                self.say("TimePasses", end)
        super()._advance(milliseconds)


def tla(value: Any) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, dict):
        return "[" + ", ".join(f"{key} |-> {tla(item)}" for key, item in value.items()) + "]"
    return "<<" + ",\n     ".join(tla(item) for item in value) + ">>"


def main() -> None:
    logging.disable(logging.CRITICAL)
    runs, path = int(sys.argv[1]), sys.argv[2]
    plant: Any = contextlib.nullcontext()
    if len(sys.argv) > 3 and sys.argv[3]:
        from cortex.tests.simulation.test_interventions_hold import PLANTED

        plant = PLANTED[sys.argv[3]][0]()
    stories, broken = [], Counter[str]()
    with plant:
        for seed in range(runs):
            story = WatchedStory(Tape(seed), NETWORK)
            ended = play(story, steps=40)
            stories.append(story.steps)
            if ended is not None:
                broken[ended.promise] += 1
    head = " MODULE Traces ".center(78, "-")
    with open(path, "w") as file:
        file.write(f"{head}\n\\* Written by the simulator. Do not edit.\nTraces ==\n  ")
        file.write(tla(stories) + "\n" + "=" * 78 + "\n")
    with open(path.removesuffix(".tla") + ".json", "w") as file:
        json.dump(stories, file)
    print(f"{runs} runs, {sum(map(len, stories))} steps; promises broken in {broken.total()} runs {dict(broken)}")


if __name__ == "__main__":
    main()

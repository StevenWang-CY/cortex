"""A room, somebody who puts things into it on request, and a memory that outlives them."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from countermand.coordinator import LET_GO_AFTER_MS
from countermand.journal import Change, Inverse, Journal, Kept, Permission, Place
from countermand.lab import Crash
from countermand.participant import (
    Absent,
    Do,
    Failure,
    Gone,
    Left,
    Made,
    Moment,
    Participant,
    Ready,
    Refused,
    Report,
    Standing,
    Step,
    Stuck,
    Undo,
    Undone,
)

END = 1_000


def step(name: str = "lamp", *, grant: str = "grant-1", ends: int = END) -> Step:
    return Step(name, grant, "digest-1", ends, act=name)


def do(
    *steps: Step, by: str = "A", at: int = 1, let_go_after: int = LET_GO_AFTER_MS
) -> Do:
    return Do(Place(by, at), 1, let_go_after, steps or (step(),))


def undo(
    *steps: Permission, name: str = "undo-1", asked: bool = True, since: int = 0,
    by: str = "A", at: int = 2,
) -> Undo:
    why = "asked" if asked else "tidying up"
    return Undo(name, why, asked, since, Place(by, at), steps or (step(),))


@dataclass
class Room:
    """``things`` and ``kept`` survive a death."""

    things: dict[str, str] = field(default_factory=dict)
    kept: Kept = field(default_factory=Kept)
    labels: set[str] = field(default_factory=set)
    """By its label a thing is known until somebody has written down what it is."""
    count: Counter[str] = field(default_factory=Counter)
    """How often each thing was made."""
    wall: int = 0
    full: bool = False
    fatal: int = -1
    visited: list[str] = field(default_factory=list)
    sent: list[dict[str, Any]] = field(default_factory=list)
    numbers: dict[tuple[str, str, int], dict[str, Any]] = field(default_factory=dict)
    """What was ever said, by command, step and number."""
    troubles: list[str] = field(default_factory=list)
    fails: dict[str, Exception] = field(default_factory=dict)
    closed: Refused | None = None
    during: dict[str, Callable[[], None]] = field(default_factory=dict)
    """What somebody else does at a point in the middle of it all."""
    journal: Journal = field(init=False)
    participant: Participant = field(init=False)

    def __post_init__(self) -> None:
        self.wake()
        self.participant.connected("A")

    def wake(self) -> None:
        self.journal = Journal(self.kept, keep=self._write)
        self.participant = Participant(self.journal, effects=self, host=self)

    def live(self, work: Callable[[], None], fatal: int) -> bool:
        """Do it, but die at the point with this number. Then start again and say hello."""

        self.visited.clear()
        self.fatal = fatal
        try:
            work()
        except Crash:
            self.fatal = -1
            self.wake()
            self.participant.connected("A")
            return False
        self.fatal = -1
        return True

    def _at(self, where: str) -> None:
        self.visited.append(where)
        if len(self.visited) == self.fatal:
            raise Crash(where)
        if where in self.fails:
            raise self.fails[where]
        self.during.pop(where, lambda: None)()

    def _write(self, change: Change) -> None:
        self._at("write")
        if self.full:
            raise OSError("disk full")
        self.kept = self.kept.after(change)
        self._at("written")

    # -- effects

    def prepare(self, act: str) -> Ready:
        self._at("prepare")
        return Ready({"mark": f"{act} {self.made}"})

    def make(self, act: str, inverse: Inverse, amend: Callable[[Inverse], None]) -> Made:
        self._at("make")
        self.things[inverse["mark"]] = "as made"
        self.labels.add(inverse["mark"])
        self.count[act] += 1
        self._at("made")
        amend({**inverse, "seen": True})
        return Made("It is there", inverse["mark"])

    def find(self, inverse: Inverse) -> Standing | Absent:
        self._at("find")
        known = self.things if "seen" in inverse else self.labels
        return Standing({**inverse, "seen": True}) if inverse["mark"] in known else Absent()

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        self._at("take back")
        state = self.things.get(inverse["mark"])
        if state is None:
            return Gone("Somebody took it away", None)
        if state == "changed" or (state == "in use" and not asked):
            return Left("It is somebody else's", None)
        del self.things[inverse["mark"]]
        self._at("taken back")
        return Undone("It is gone", None)

    # -- everything else

    def clock(self) -> Moment:
        return Moment(self.wall, 0)

    def gate(self, command: Do) -> Refused | None:
        return self.closed

    def word(self, report: Report) -> dict[str, Any]:
        code = report.outcome.code if isinstance(report.outcome, Failure) else ""
        return {
            "to": report.to, "why": report.why, "step": report.step.step, "number": report.number,
            "says": type(report.outcome).__name__, "code": code, "detail": report.outcome.detail,
            "since": report.since and report.since.wall,
        }

    def send(self, body: dict[str, Any]) -> None:
        self._at("send")
        known = self.numbers.setdefault((body["to"], body["step"], body["number"]), body)
        if known != body:
            pytest.fail(f"one number has two contents: {known} and {body}")
        self.sent.append(body)

    def trouble(self, error: Exception) -> None:
        self.troubles.append(str(error))

    # -- what a test looks at

    @property
    def made(self) -> int:
        return self.count.total()

    def says(self) -> list[str]:
        """Everything that was said since the last time."""

        said, self.sent = [body["says"] for body in self.sent], []
        return said

    def phase(self, name: str = "lamp") -> str | None:
        entry = self.journal.get(name)
        return entry.phase.value if entry else None

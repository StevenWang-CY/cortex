"""A few desks, one after another, a room, and a network that keeps no promises.

A desk has things put into the room and, sooner or later, wants them gone. What
it asks arrives late, twice, out of order or never. The room's participant may
die at any line, its disk may refuse a write, its hand may slip, and somebody
may set its clock. Nobody may be there for a while, and what is old by then is let
go of. A desk may be replaced by another one, which knows everything the last one
knew, but whose own clock begins anew.

A desk is as simple as a coordinator can be. Of all answers to one command it
believes the one with the highest number, and it asks again until one of them
says that nothing is left.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from unittest.mock import patch

import pytest
from room import END, Room, do, step

from countermand import journal, participant
from countermand.journal import Change, Entry, Inverse, Journal, Kept, Phase, Place
from countermand.lab import Broken, Crash, Findings, Flight, Move, Tape, Weather, World, explore
from countermand.participant import (
    WORD_HOLDS_MS,
    Gone,
    Left,
    Nothing,
    Participant,
    Refused,
    Report,
    Step,
    Stuck,
    Undo,
    Undone,
    Unmade,
    Unsure,
)

DESKS = "ABC"
MOST_STEPS = 4
NOTHING_LEFT = ("Undone", "Gone", "Nothing")
"""What a desk may hear when nothing is there any more."""
WEATHER = Weather(ordered=False, duplicate=0.2, lose=0.1, crash=0.03)
BREAKS = 3
"""So often nobody is there for ten minutes."""
LETS_GO = WORD_HOLDS_MS * BREAKS // 2
"""After two breaks nobody looks after a change any more. That it was let go of is known until
after the third, and no desk asks later than that."""
KNOWN = LETS_GO - 60 * END
"""So long after a desk has wanted something, whoever asks for it hears that it was left, if it
was. The rest is for a clock that somebody sets."""
LONG = 4 * LETS_GO
"""By then everything is over, whatever somebody did to the clock."""

ONCE = "made at most once"
GONE = "undone means gone"
NO = "a no is for good"
SAME = "one number, one content"
THEIRS = "nobody loses what they use"
HEEDED = "whoever has just asked is heeded"
ENDS = "every story ends"
FORGOTTEN = "nothing is remembered for ever"
NEW = "what is new is not shut out"


@dataclass
class StormyRoom(Room):
    """The same room, where things go wrong by chance and letters travel."""

    world: World | None = None
    slips: float = 0.0
    refuses: float = 0.0
    """How often the disk does not take a write."""
    asked: bool = False
    """Whether the person has just asked for it back, read off the command at hand."""
    taken: list[str] = field(default_factory=list)
    """What went while somebody was using it, and nobody had just asked for that."""
    kept_back: list[str] = field(default_factory=list)
    """What stayed for no other reason than that somebody was using it, although they had
    just asked for it."""

    def _at(self, where: str) -> None:
        if self.world is not None and not self.world.calm:
            self.world.may_crash("room", where)
            if self.world.tape.chance(self._trouble_at(where)):
                self.world.note("room", f"trouble with: {where}")
                raise OSError(where)
        super()._at(where)

    def _trouble_at(self, where: str) -> float:
        return {"write": self.refuses, "written": 0.0, "send": 0.0}.get(where, self.slips)

    def undo(self, inverse: Inverse, asked: bool) -> Undone | Gone | Left | Stuck:
        in_use = self.things.get(inverse["mark"]) == "in use"
        outcome = super().undo(inverse, asked)
        if in_use and isinstance(outcome, Undone) and not self.asked:
            self.taken.append(inverse["mark"])
        if in_use and isinstance(outcome, Left) and self.asked:
            self.kept_back.append(inverse["mark"])
        return outcome

    def send(self, body: dict[str, Any]) -> None:
        assert self.world is not None
        self._at("send")
        known = self.numbers.setdefault((body["to"], body["step"], body["number"]), body)
        if known != body:
            raise Broken(SAME, f"{known} and {body}")
        self.world.send("room", "desk", body, f"{body['step']}: {body['says']}")

    def trouble(self, error: Exception) -> None:
        if not isinstance(error, OSError):
            raise error


class Errands:
    """A few errands, from the first request to the last answer."""

    def __init__(self, tape: Tape) -> None:
        self.world = World(tape, WEATHER.some_of(tape))
        self.somebody_sets_the_clock = tape.chance(0.6)
        self.desks_change = tape.chance(0.6)
        self.old_greetings = tape.chance(0.4)
        self.breaks = BREAKS if tape.chance(0.6) else 0
        self.room = StormyRoom(
            slips=0.1 if tape.chance(0.4) else 0.0, refuses=0.05 if tape.chance(0.4) else 0.0
        )
        self.room.world = self.world
        self.desk = "A"
        self.met = ["A"]
        self.moment = 0
        """The desk's own clock. It begins anew with every desk."""
        self.granted: dict[str, tuple[Step, str]] = {}
        self.undos: dict[str, Undo] = {}
        self.asked_back = 0
        self.answers: dict[tuple[str, str], dict[str, Any]] = {}
        """The latest word about each step, by command."""
        self.theirs: set[str] = set()
        """Things of which a desk has heard that they stay."""
        self.wanted_at: dict[str, int] = {}
        self.asked_too_late: set[str] = set()
        """Things that stay, and that somebody has asked for when nobody had to know that."""
        self.refused: dict[str, int] = {}
        """How often each thing had been made when a desk heard that it would not be."""

    # -- what can happen

    def moves(self) -> Sequence[Move]:
        moves = [Move(flight.label, self._deliver(flight), 5) for flight in self.world.arrivals()]
        moves.append(Move("time passes", self._wait, 2))
        if self.breaks:
            moves.append(Move("a break", self._break))
        moves.append(Move("the desk says hello", lambda: self._greet(self.desk), 2))
        if len(self.granted) < MOST_STEPS:
            moves.append(Move("the desk wants something", self._ask, 3))
        if self.granted:
            moves.append(Move("the desk wants something gone", self._ask_back, 3))
        if self.room.things:
            moves.append(Move("somebody uses it", self._use))
        if self.somebody_sets_the_clock:
            moves.append(Move("somebody sets the clock", self._set_the_clock))
        if self.desks_change and self.desk != DESKS[-1]:
            moves.append(Move("another desk", self._change_desks))
        if self.old_greetings and len(self.met) > 1:
            old = self.met[:-1]
            moves.append(Move("an old hello", lambda: self._greet(self.world.tape.pick(old))))
        moves.append(Move("the room is closed, or opened again", self._close))
        return moves

    def _wait(self) -> None:
        self._pass(self.world.tape.pick([10, 300, END]))

    def _break(self) -> None:
        self.breaks -= 1
        self._pass(WORD_HOLDS_MS)

    def _pass(self, milliseconds: int) -> None:
        self.world.pass_time(milliseconds)
        self.room.wall += milliseconds

    def _set_the_clock(self) -> None:
        by = self.world.tape.pick([-10, 10, -END, END, -5 * END, 5 * END])
        self.world.note("clock", f"set by {by}")
        self.room.wall += by

    def _use(self) -> None:
        mark = self.world.tape.pick(sorted(self.room.things))
        self.room.things[mark] = self.world.tape.pick(["in use", "changed"])
        self.world.note("somebody", f"{mark} is {self.room.things[mark]}")

    def _close(self) -> None:
        self.room.closed = None if self.room.closed else Refused("paused", "Not now")

    def _change_desks(self) -> None:
        self.desk, self.moment = DESKS[DESKS.index(self.desk) + 1], 0
        self.world.note("desk", f"is {self.desk} now")

    def _next_moment(self) -> int:
        self.moment += 1
        return self.moment

    def _ask(self) -> None:
        first = len(self.granted)
        steps = [
            step(f"step-{first + n}", grant=f"grant-{first}", ends=self.room.wall + END)
            for n in range(self.world.tape.pick([1, 2]))
        ]
        self.granted.update({one.step: (one, self.desk) for one in steps})
        self.wanted_at.update({one.step: self.world.now for one in steps})
        command = do(*steps, by=self.desk, at=self._next_moment(), let_go_after=LETS_GO)
        self.world.send("desk", "room", (self.desk, "do", command), "make it")

    def _ask_back(self, name: str | None = None) -> None:
        """The same command again, or a new one."""

        name = name or self.world.tape.pick(sorted(self.granted))
        permission, granter = self.granted[name]
        known = self.undos.get(name)
        # Where old greetings are about, nobody can know whose permission a stranger
        # takes back. So a desk takes back only its own then, or repeats the last one.
        may_ask = granter == self.desk or not self.old_greetings
        if may_ask and (known is None or self.world.tape.chance(0.3)):
            self.asked_back += 1
            asked = self.world.calm or self.world.tape.chance(0.5)
            place = Place(self.desk, self._next_moment())
            known = Undo(
                f"undo-{self.asked_back}", "", asked, self.room.wall, place, (permission,)
            )
            self.undos[name] = known
        if known is not None:
            self.world.send("desk", "room", (self.desk, "undo", known), f"undo {name}")

    # -- arrivals

    def _in_the_room(self, work: Callable[[], None]) -> None:
        try:
            work()
        except Crash:
            self.room.wake()

    def _greet(self, desk: str) -> None:
        if desk not in self.met:
            self.met.append(desk)
        self._in_the_room(lambda: self.room.participant.connected(desk))

    def _deliver(self, flight: Flight) -> Callable[[], None]:
        def act() -> None:
            body = self.world.receive(flight)
            if flight.target == "desk":
                self._read(body)
                return
            desk, kind, command = body
            participant = self.room.participant
            if kind == "heard":
                heard = [(e.step, e.said) for e in self.room.journal if e.word and e.word.body == command]
                self._in_the_room(lambda: participant.heard(heard))
                return
            self._introduce(desk, kind, command)
            if kind == "undo":
                ago = self.room.wall - command.since
                self.room.asked = command.asked and 0 <= ago < WORD_HOLDS_MS
                self.asked_too_late |= {
                    one.step for one in command.steps
                    if one.step in self.theirs and self.world.now - self.wanted_at[one.step] > KNOWN
                }
            self._in_the_room(lambda: getattr(self.room.participant, kind)(command))

        return act

    def _introduce(self, desk: str, kind: str, command: Any) -> None:
        """Whoever is new says hello first, except that an undo of its own may overtake that.

        A desk that was replaced before it was ever met says nothing any more.
        """

        new = desk not in self.met and (self.old_greetings or desk > max(self.met))
        own = kind == "undo" and self.granted[command.steps[0].step][1] == command.place.epoch
        if new and not (own and self.world.tape.chance(0.5)):
            self._greet(desk)

    def _read(self, body: dict[str, Any]) -> None:
        name, known = body["step"], self.answers.get((body["to"], body["step"]))
        if known is None or known["number"] < body["number"]:
            self.answers[body["to"], name] = body
        if body["says"] == "Left":
            self.theirs.add(name)
        if body["says"] in ("Refused", "Unmade"):
            self.refused.setdefault(name, self.room.count[name])
        self.world.send("desk", "room", (self.desk, "heard", body), "heard")

    def _said_to_be_gone(self) -> set[str]:
        """Steps of which the latest answer to one of the undos says so."""

        return {
            name for (to, name), answer in self.answers.items()
            if to.startswith("undo") and answer["says"] in NOTHING_LEFT
        }

    # -- the promises

    def check(self) -> None:
        for name, times in self.room.count.items():
            if times > 1:
                raise Broken(ONCE, f"{name} was made {times} times")
            if times > self.refused.get(name, times):
                raise Broken(NO, f"{name} was made, although it was said that it would not be")
        if self.room.taken:
            raise Broken(THEIRS, f"{self.room.taken} went while in use")
        if self.room.kept_back:
            raise Broken(HEEDED, f"{self.room.kept_back} stayed, although somebody asked")
        there = {mark.split(" ")[0] for mark in self.room.things}
        if lies := there & self._said_to_be_gone() - self.asked_too_late:
            raise Broken(GONE, f"{sorted(lies)} still there")

    def finish(self) -> None:
        self.world.heal()
        self.room.closed, self.old_greetings = None, False
        for _ in range(4):
            self._greet(self.desk)
            for name in self.granted.keys() - self._said_to_be_gone() - self.theirs:
                self._ask_back(name)
            self._deliver_everything()
        if never := self.granted.keys() - self._said_to_be_gone() - self.theirs:
            raise Broken(ENDS, f"{sorted(never)} never came to an end")
        self.room.wall += LONG
        self._greet(self.desk)
        self._deliver_everything()
        if len(self.room.journal):
            raise Broken(FORGOTTEN, str(list(self.room.journal)))
        self._ask_for_one_more()

    def _deliver_everything(self) -> None:
        while arrivals := self.world.arrivals():
            self._deliver(self.world.tape.pick(arrivals))()
            self.check()

    def _ask_for_one_more(self) -> None:
        """The clock is set right again, however wrong it was."""

        self.room.wall = 0
        command = do(step("new", grant="new"), by=self.desk, at=self._next_moment())
        self.room.participant.do(command)
        if not self.room.count["new"]:
            raise Broken(NEW, f"over: {self.room.kept.over}, from {self.room.kept.forgotten}")


def _tell(findings: Findings) -> str:
    return "\n".join(
        f"{failure.promise}: {failure.detail} (seed {failure.seed})\n"
        + "\n".join(f"  {note.who}: {note.kind} {note.text}" for note in failure.notes)
        for failure in findings.failures.values()
    )


@pytest.mark.parametrize("part", range(4))
def test_the_promises_hold_on_a_network_that_keeps_none(part: int) -> None:
    findings = explore(Errands, seeds=range(part * 1_000, part * 1_000 + 1_000), steps=45)
    assert findings.held, _tell(findings)


# -- mistakes, planted one at a time -------------------------------------------


def _an_early_undo_is_not_written_down() -> Any:
    def void(self: Journal, go: Any, word: Any) -> Entry:
        asked = go.asked
        return Entry(asked.step, asked.grant, asked.digest, 0, Phase.VOID, go.place, word=word)

    return patch.object(Journal, "void", void)


def _what_is_forgotten_leaves_no_trace() -> Any:
    return patch.object(journal, "_passed", lambda over, dropped, speaking: over)


def _what_is_forgotten_is_told_by_its_end() -> Any:
    """Whatever ends before the latest thing that was forgotten counts as forgotten."""

    real = Kept.after

    def after(self: Kept, change: Change) -> Kept:
        ends = [entry.ends for entry in self.entries if entry.step in change.drop]
        kept = real(self, change)
        return replace(kept, over=(), forgotten=max([self.forgotten, *ends]))

    return patch.object(Kept, "after", after)


def _an_empty_memory_counts_from_one() -> Any:
    def blank(self: Participant, command: Any, step: Any, lost: bool) -> Any:
        since = self._host.clock()
        return self._word(Report(command.id, command.why, step, Nothing("", None), 1, since))

    return patch.object(Participant, "_blank", blank)


def _an_error_means_that_nothing_happened() -> Any:
    real = Participant._make

    def make(self: Participant, step: Any, inverse: Any) -> Any:
        made = real(self, step, inverse)
        return Unmade(made.code, made.detail) if isinstance(made, Unsure) else made

    return patch.object(Participant, "_make", make)


def _nothing_is_tidied_up() -> Any:
    return patch.object(Journal, "sweep", lambda self, now, spare=(): ())


def _whoever_asks_the_person_wanted_it() -> Any:
    real = Participant._reverse
    return patch.object(Participant, "_reverse", lambda self, entry, asked: real(self, entry, True))


def _a_word_holds_for_ever() -> Any:
    return patch.object(participant, "word_holds", lambda since, now: True)


def _a_word_is_worth_nothing() -> Any:
    return patch.object(participant, "word_holds", lambda since, now: False)


def _what_was_left_is_forgotten_once_that_is_heard() -> Any:
    """Everybody knows how it ended, so nothing has to be known of it."""

    real = Journal.sweep

    def sweep(self: Journal, now: int, spare: Any = ()) -> Any:
        left = [e.step for e in self if e.phase is Phase.LEFT and e.heard and now >= e.ends]
        if left:
            self._write(Change(self.epoch, self._kept.forgotten, drop=tuple(left)))
        return real(self, now, spare)

    return patch.object(Journal, "sweep", sweep)


def _what_is_let_go_of_is_forgotten() -> Any:
    """It is over, so nothing has to be known of it."""

    def let_go(self: Journal, step: str, until: int) -> None:
        self._write(Change(self.epoch, 0, drop=(step,)))

    return patch.object(Journal, "let_go", let_go)


MISTAKES: dict[Callable[[], Any], set[str]] = {
    _an_early_undo_is_not_written_down: {GONE},
    _what_is_forgotten_leaves_no_trace: {GONE, ONCE, NO},
    _what_is_forgotten_is_told_by_its_end: {NEW},
    _an_empty_memory_counts_from_one: {SAME},
    _an_error_means_that_nothing_happened: {ENDS, GONE, NO},
    _nothing_is_tidied_up: {FORGOTTEN},
    _whoever_asks_the_person_wanted_it: {THEIRS},
    _a_word_holds_for_ever: {THEIRS},
    _a_word_is_worth_nothing: {HEEDED},
    _what_is_let_go_of_is_forgotten: {GONE},
    _what_was_left_is_forgotten_once_that_is_heard: {GONE},
}


@pytest.mark.parametrize("plant", MISTAKES, ids=lambda plant: plant.__name__.strip("_"))
def test_the_laboratory_finds_each_rule_when_it_is_missing(plant: Callable[[], Any]) -> None:
    with plant():
        findings = explore(Errands, seeds=6_000, steps=45, until=MISTAKES[plant], simplify=False)
    assert MISTAKES[plant] & set(findings.broken), f"{findings.runs} runs, and nobody noticed"


def test_every_promise_can_be_broken() -> None:
    assert set().union(*MISTAKES.values()) == {
        ONCE, GONE, NO, SAME, THEIRS, HEEDED, ENDS, FORGOTTEN, NEW,
    }

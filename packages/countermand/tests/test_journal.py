"""The rules a participant lives by, one at a time and then under pressure."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from countermand import (
    Again,
    Change,
    Go,
    Journal,
    JournalError,
    No,
    Nothing,
    Phase,
    Refusal,
    Reverse,
)
from countermand.lab import Broken, Move, Tape, World, explore

GRANT, DIGEST, END = "grant-1", "digest-1", 1_000


def begun(now: int = 0) -> Journal:
    journal = Journal()
    journal.begin("s", GRANT, DIGEST, END, {"tab": 9}, now)
    return journal


def test_a_step_is_written_down_before_it_is_made() -> None:
    written: list[Change] = []
    journal = Journal(keep=written.append)
    assert isinstance(journal.admit("s", GRANT, DIGEST, END, 0), Go)
    assert written == []
    journal.begin("s", GRANT, DIGEST, END, {"tab": 9}, 0)
    assert written[0].put is not None and written[0].put.phase is Phase.BEGUN


def test_a_write_that_fails_changes_nothing() -> None:
    def full(_: Change) -> None:
        raise OSError("disk full")

    journal = Journal(keep=full)
    with pytest.raises(OSError):
        journal.begin("s", GRANT, DIGEST, END, {}, 0)
    assert journal.get("s") is None
    with pytest.raises(OSError):
        journal.recall("s", GRANT, DIGEST, END, 0)
    assert journal.get("s") is None


def test_the_same_command_twice_is_reported_twice_and_made_once() -> None:
    journal = begun()
    journal.finish("s", "proof", 1)
    again = journal.admit("s", GRANT, DIGEST, END, 2)
    assert isinstance(again, Again) and again.entry.proof == "proof"


def test_an_undo_that_arrives_first_still_counts() -> None:
    journal = Journal()
    assert isinstance(journal.recall("s", GRANT, DIGEST, END, 10), Nothing)
    late = journal.admit("s", GRANT, DIGEST, END, 11)
    assert isinstance(late, No) and late.why is Refusal.REPLAYED


def test_nothing_is_forgotten_while_the_permission_lives() -> None:
    journal = begun()
    journal.finish("s", "proof", 1)
    assert isinstance(journal.recall("s", GRANT, DIGEST, END, 2), Reverse)
    journal.undone("s", 3)
    journal.settle("s", 4)
    assert journal.get("s") is not None
    assert isinstance(journal.admit("s", GRANT, DIGEST, END, END - 1), No)
    assert journal.sweep(END) == ("s",)
    expired = journal.admit("s", GRANT, DIGEST, END, END)
    assert isinstance(expired, No) and expired.why is Refusal.EXPIRED


def test_setting_the_clock_back_does_not_revive_a_permission() -> None:
    journal = begun()
    journal.fail("s", 1)
    journal.settle("s", END + 5)
    assert len(journal) == 0
    revived = journal.admit("s", GRANT, DIGEST, END, 0)
    assert isinstance(revived, No) and revived.why is Refusal.EXPIRED


def test_what_someone_else_changed_is_left_alone_for_good() -> None:
    journal = begun()
    journal.finish("s", "proof", 1)
    journal.leave("s", 2)
    assert isinstance(journal.recall("s", GRANT, DIGEST, END, 3), Nothing)
    with pytest.raises(JournalError):
        journal.undone("s", 4)


def test_another_permission_cannot_touch_the_step() -> None:
    journal = begun()
    other = journal.admit("s", "grant-2", DIGEST, END, 1)
    assert isinstance(other, No) and other.why is Refusal.MISMATCH
    assert isinstance(journal.recall("s", "grant-2", DIGEST, END, 1), No)


class Unreliable:
    """A coordinator, one participant, and a network that keeps no promises."""

    def __init__(self, tape: Tape, *, remembers_early_undo: bool, forgets_when_settled: bool) -> None:
        self.world = World(tape)
        self.world.weather.ordered = False
        self.world.weather.duplicate = 0.2
        self.remembers_early_undo = remembers_early_undo
        self.forgets_when_settled = forgets_when_settled
        self.journal = Journal()
        self.made = 0
        self.standing = False
        self.confirmed = False
        self.undo_sent = False
        self.world.send("desk", "tab", ("do",), "do")

    def moves(self) -> Sequence[Move]:
        moves = [Move("arrive", self._arrive(f), 3) for f in self.world.arrivals()]
        moves.append(Move("time", lambda: self.world.pass_time(self.world.tape.pick([1, 50, 600]))))
        if not self.undo_sent:
            moves.append(Move("undo", self._undo))
        return moves

    def _undo(self) -> None:
        self.undo_sent = True
        self.world.send("desk", "tab", ("undo",), "undo")

    def _arrive(self, flight):  # type: ignore[no-untyped-def]
        def act() -> None:
            kind = self.world.receive(flight)[0]
            now = self.world.now
            if kind == "do":
                if isinstance(self.journal.admit("s", GRANT, DIGEST, END, now), Go):
                    self.journal.begin("s", GRANT, DIGEST, END, {}, now)
                    self.made += 1
                    self.standing = True
                    self.journal.finish("s", "proof", now)
            elif kind == "undo":
                known = self.journal.get("s") is not None
                recall = self.journal.recall("s", GRANT, DIGEST, END, now)
                if isinstance(recall, Reverse):
                    self.standing = False
                    self.journal.undone("s", now)
                elif not known and not self.remembers_early_undo:
                    self.journal = Journal(latest=self.journal.latest)
                self.world.send("tab", "desk", ("undone",), "undone")
            elif kind == "undone":
                self.confirmed = True
                self.world.send("desk", "tab", ("settled",), "settled")
            elif kind == "settled":
                self.journal.settle("s", now)
                if self.forgets_when_settled:
                    self.journal = Journal(latest=now)

        return act

    def check(self) -> None:
        if self.made > 1:
            raise Broken("made at most once", f"made {self.made} times")

    def finish(self) -> None:
        self.world.heal()
        while arrivals := self.world.arrivals():
            self._arrive(arrivals[0])()
        if self.confirmed and self.standing:
            raise Broken("undone means gone", "the undo was confirmed and the change still stands")


def test_the_rules_hold_on_a_network_that_keeps_no_promises() -> None:
    findings = explore(
        lambda tape: Unreliable(tape, remembers_early_undo=True, forgets_when_settled=False),
        seeds=1_500, steps=30,
    )
    assert findings.held, findings.failures


@pytest.mark.parametrize(
    ("remembers", "forgets", "promise"),
    [(False, False, "undone means gone"), (True, True, "made at most once")],
)
def test_the_laboratory_finds_each_rule_when_it_is_missing(
    remembers: bool, forgets: bool, promise: str
) -> None:
    findings = explore(
        lambda tape: Unreliable(tape, remembers_early_undo=remembers, forgets_when_settled=forgets),
        seeds=400, steps=30,
    )
    failure = findings.failures[promise]
    arrivals = [note.text for note in failure.notes if note.kind == "arrive"]
    assert len(arrivals) <= 8, arrivals

"""The rules a participant lives by, one at a time."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from countermand.journal import (
    CLOSED,
    COORDINATORS,
    Change,
    Entry,
    Go,
    Journal,
    JournalError,
    Kept,
    Permission,
    Phase,
    Place,
    Word,
)

ASKED = Permission("s", "grant-1", "digest-1", ends=1_000)
UNTIL = 5_000
"""Nobody asks for it back any more after that."""
GRANTED, WANTED_BACK = Place("A", 5), Place("A", 9)
MADE, UNDONE = Word("grant-1", 1, "made", {"n": 1}), Word("undo-1", 2, "undone", {"n": 2})


class Disk:
    """What a store would hold. A journal can be opened on it again at any time."""

    def __init__(self, kept: Kept = Kept(epoch="A")) -> None:
        self.kept = kept
        self.changes: list[Change] = []
        self.full = False

    def write(self, change: Change) -> None:
        if self.full:
            raise OSError("disk full")
        self.changes.append(change)
        self.kept = self.kept.after(change)

    def open(self) -> Journal:
        return Journal(self.kept, keep=self.write)


def admitted(journal: Journal, asked: Permission = ASKED, now: int = 0) -> Go:
    go = journal.admit(asked, GRANTED, now=now)
    assert isinstance(go, Go)
    return go


def begun(disk: Disk | None = None) -> Journal:
    journal = (disk or Disk()).open()
    journal.begin(admitted(journal), {"tab": 9}, UNTIL)
    return journal


def done(disk: Disk | None = None) -> Journal:
    journal = begun(disk)
    journal.finish("s", MADE)
    return journal


def void(journal: Journal, asked: Permission = ASKED, place: Place = WANTED_BACK) -> Journal:
    unknown = journal.recall(asked, place)
    assert isinstance(unknown, Go)
    journal.void(unknown, UNDONE)
    return journal


def closed(phase: Phase, disk: Disk | None = None) -> Journal:
    disk = disk or Disk()
    if phase in (Phase.VOID, Phase.LOST):
        disk.kept = replace(disk.kept, damaged=phase is Phase.LOST)
        return void(disk.open())
    if phase is Phase.FAILED:
        journal = disk.open()
        journal.refuse(admitted(journal), MADE)
        return journal
    journal = done(disk)
    (journal.undone if phase is Phase.UNDONE else journal.leave)("s", UNDONE)
    return journal


def test_a_step_is_written_down_before_it_is_made() -> None:
    disk = Disk()
    journal = disk.open()
    go = admitted(journal)
    assert disk.changes == []
    journal.begin(go, {"tab": 9}, UNTIL)
    (change,) = disk.changes
    assert change.put is not None and change.put.phase is Phase.BEGUN
    assert change.put.inverse == {"tab": 9} and change.put.place == GRANTED
    assert change.put.until == UNTIL


def test_what_came_of_it_and_the_report_are_one_write() -> None:
    disk = Disk()
    journal = begun(disk)
    before = len(disk.changes)
    journal.finish("s", MADE)
    journal.undone("s", UNDONE)
    finished, undone = (change.put for change in disk.changes[before:])
    assert finished is not None and (finished.phase, finished.word) == (Phase.DONE, MADE)
    assert undone is not None and (undone.phase, undone.word) == (Phase.UNDONE, UNDONE)


def test_a_write_that_fails_changes_nothing() -> None:
    disk = Disk(Kept())
    disk.full = True
    journal = disk.open()
    with pytest.raises(OSError, match="full"):
        journal.begin(Go(ASKED, GRANTED), {}, UNTIL)
    with pytest.raises(OSError, match="full"):
        void(journal)
    with pytest.raises(OSError, match="full"):
        journal.turn("A")
    assert list(journal) == [] and journal.epoch is None


def test_everything_survives_that_was_written() -> None:
    disk = Disk()
    journal = done(disk)
    journal.hear("s", 1)
    void(journal, replace(ASKED, step="t", ends=0))
    journal.sweep(1)
    journal.turn("B")
    again = disk.open()
    assert list(again) == list(journal) and len(again) == 1
    assert (again.epoch, disk.kept.over) == ("B", (WANTED_BACK,))


def test_the_same_command_twice_is_answered_twice_and_admitted_once() -> None:
    again = done().admit(ASKED, GRANTED, now=2)
    assert isinstance(again, Entry) and again.word == MADE


def test_an_undo_that_arrives_first_still_counts() -> None:
    journal = closed(Phase.VOID)
    late = journal.admit(ASKED, GRANTED, now=11)
    assert isinstance(late, Entry) and late.phase is Phase.VOID


def test_a_step_belongs_to_one_permission() -> None:
    journal = done()
    for other in (replace(ASKED, grant="grant-2"), replace(ASKED, digest="digest-2")):
        assert journal.admit(other, Place("A", 7), now=1) is None
        assert journal.recall(other, WANTED_BACK) is None


def test_what_was_left_alone_stays_so_for_good() -> None:
    journal = closed(Phase.LEFT)
    with pytest.raises(JournalError):
        journal.undone("s", UNDONE)


def test_more_can_become_known_about_what_stands() -> None:
    journal = done()
    journal.hear("s", MADE.number)
    journal.amend("s", {"tab": 9, "rests": "elsewhere"})
    entry = journal.get("s")
    # Nothing has to be said about that.
    assert entry is not None and entry.inverse["rests"] == "elsewhere"
    assert (entry.phase, entry.word, entry.heard) == (Phase.DONE, MADE, True)


@pytest.mark.parametrize("open_step", [begun, done])
def test_what_is_kept_for_good_is_let_go(open_step: Callable[[], Journal]) -> None:
    """Whether it was made for certain, or nobody can tell."""

    journal = open_step()
    journal.release("s")
    entry = journal.recall(ASKED, WANTED_BACK)
    assert isinstance(entry, Entry) and (entry.phase, dict(entry.inverse)) == (Phase.LEFT, {})
    assert journal.unheard() == ()


@pytest.mark.parametrize("how", ["left", "kept"])
def test_what_was_left_is_known_as_long_as_somebody_may_ask_for_it(how: str) -> None:
    """That there was nothing to take back would not be true."""

    disk = Disk()
    journal = closed(Phase.LEFT, disk) if how == "left" else done(disk)
    if how == "kept":
        journal.release("s")
    said = 2 if how == "left" else 1
    journal.hear("s", said)
    assert journal.sweep(999) == () and journal.unheard() == ()
    assert journal.sweep(1_000) == journal.sweep(UNTIL - 1) == ()
    for opened in (journal, disk.open()):
        entry = opened.recall(ASKED, WANTED_BACK)
        assert isinstance(entry, Entry) and entry.phase is Phase.LEFT
        # Its name is enough. How to undo it, and what was said about it, are gone.
        assert (dict(entry.inverse), entry.word, entry.said) == ({}, None, said)
    assert journal.sweep(UNTIL) == ("s",) and disk.open().get("s") is None


def test_what_is_closed_has_nothing_to_let_go() -> None:
    journal = closed(Phase.UNDONE)
    journal.release("s")
    journal.release("something else")
    assert [entry.phase for entry in journal.unheard()] == [Phase.UNDONE]
    with pytest.raises(JournalError, match="'s' is undone, expected begun or done"):
        journal.let_go("s", 9_999)


@pytest.mark.parametrize("open_step", [begun, done])
def test_what_nobody_asks_for_any_more_is_left_and_known_for_a_while(
    open_step: Callable[[Disk], Journal],
) -> None:
    disk = Disk()
    journal = open_step(disk)
    said = 0 if open_step is begun else MADE.number
    journal.let_go("s", 5_000)
    for opened in (journal, disk.open()):
        entry = opened.recall(ASKED, WANTED_BACK)
        assert isinstance(entry, Entry) and entry.phase is Phase.LEFT
        # Nothing is left of how to undo it, and nothing has to be said about it.
        assert (dict(entry.inverse), entry.word, entry.said) == ({}, None, said)
        assert opened.unheard() == () and opened.sweep(4_999) == ()
    # The next answer goes on counting.
    journal.say("s", Word("undo-1", said + 1, "left", {}))
    journal.hear("s", said + 1)
    assert journal.sweep(5_000) == ("s",)


@pytest.mark.parametrize("phase", [None, *Phase])
def test_everything_can_be_forgotten_and_is_over_then(phase: Phase | None) -> None:
    disk = Disk()
    journal = (
        disk.open() if phase is None
        else begun(disk) if phase is Phase.BEGUN
        else done(disk) if phase is Phase.DONE
        else closed(phase, disk)
    )
    before = len(disk.changes)
    journal.forget()
    assert list(journal) == [] and len(disk.changes) - before == (phase is not None)
    for opened in (journal, disk.open()):
        # Whoever knows of nothing yet may still be told of it for the first time.
        assert (opened.admit(ASKED, GRANTED, now=0) is None) == (phase is not None)
        assert isinstance(opened.admit(ASKED, Place("A", 10), now=0), Go)


def test_steps_proceed_in_order() -> None:
    journal = begun()
    with pytest.raises(JournalError, match="'s' is already known"):
        journal.begin(Go(ASKED, GRANTED), {}, UNTIL)
    journal.finish("s", MADE)
    for too_late in (journal.finish, journal.fail):
        with pytest.raises(JournalError, match="'s' is done, expected begun"):
            too_late("s", MADE)
    with pytest.raises(JournalError, match="'t' is missing"):
        journal.say("t", MADE)
    journal.undone("s", UNDONE)
    with pytest.raises(JournalError, match="'s' is undone, expected begun or done"):
        journal.amend("s", {})


# -- reports ------------------------------------------------------------------


def test_a_report_is_due_until_that_very_report_is_heard() -> None:
    journal = done()
    journal.say("s", Word("undo-1", 7, "stuck", {}))
    journal.hear("s", 1)
    assert [entry.said for entry in journal.unheard()] == [7]
    journal.hear("s", 7)
    assert journal.unheard() == ()
    journal.undone("s", Word("undo-1", 8, "undone", {}))
    assert [entry.said for entry in journal.unheard()] == [8]


def test_nothing_is_due_before_anything_was_said() -> None:
    assert begun().unheard() == ()


def test_what_is_heard_already_is_not_written_down_again() -> None:
    disk = Disk()
    journal = done(disk)
    journal.hear("s", MADE.number)
    written = len(disk.changes)
    journal.hear("s", MADE.number)
    journal.hear("something long forgotten", MADE.number)
    assert len(disk.changes) == written


# -- forgetting ---------------------------------------------------------------


@pytest.mark.parametrize("phase", sorted(CLOSED - {Phase.LEFT}))
def test_nothing_is_forgotten_while_the_permission_lives(phase: Phase) -> None:
    journal = closed(phase)
    assert journal.sweep(999) == ()
    assert isinstance(journal.admit(ASKED, GRANTED, now=999), Entry)
    # After that it may go, even if nobody heard of it: nothing is there either way.
    assert journal.sweep(1_000) == ("s",)
    assert journal.admit(ASKED, GRANTED, now=1_000) is None


def test_what_still_stands_is_not_forgotten_before_that_is_understood() -> None:
    assert begun().sweep(9_999) == ()
    assert done().sweep(9_999) == ()
    left = closed(Phase.LEFT)
    assert left.sweep(9_999) == () and [entry.word for entry in left.unheard()] == [UNDONE]
    left.hear("s", 2)
    assert left.sweep(9_999) == ("s",)


def test_what_was_said_a_moment_ago_is_spared() -> None:
    journal = closed(Phase.UNDONE)
    assert journal.sweep(9_999, spare={"s"}) == ()
    assert journal.sweep(9_999, spare={"t"}) == ("s",)


@pytest.mark.parametrize("phase", [Phase.FAILED, Phase.UNDONE, Phase.VOID])
def test_setting_the_clock_back_revives_nothing(phase: Phase) -> None:
    disk = Disk()
    journal = closed(phase, disk)
    journal.sweep(1_005)
    for opened in (journal, disk.open()):
        assert opened.admit(ASKED, GRANTED, now=0) is None


def test_a_permission_that_came_after_its_end_is_over_for_good() -> None:
    disk = Disk()
    journal = disk.open()
    assert journal.admit(ASKED, GRANTED, now=1_000) is None
    journal.miss(ASKED, GRANTED, now=1_000)
    for opened in (journal, disk.open()):
        assert opened.admit(ASKED, GRANTED, now=0) is None and list(opened) == []
        assert isinstance(opened.admit(ASKED, Place("A", 6), now=0), Go)
    written = len(disk.changes)
    journal.miss(ASKED, GRANTED, now=1_000)
    assert len(disk.changes) == written


def test_only_a_permission_that_has_ended_is_over() -> None:
    disk = Disk()
    journal = done(disk)
    written = len(disk.changes)
    journal.miss(replace(ASKED, step="t"), GRANTED, now=999)
    journal.miss(replace(ASKED, step="t"), Place("B", 5), now=1_000)
    journal.miss(ASKED, GRANTED, now=1_000)
    assert len(disk.changes) == written and disk.kept.over == ()


def test_a_clock_that_ran_ahead_shuts_nobody_out() -> None:
    disk = Disk()
    journal = disk.open()
    ahead = replace(ASKED, ends=10**15)
    void(journal, ahead)
    journal.sweep(10**15)
    # The clock is right again. What is granted now ends long before what was forgotten.
    fresh = Permission("t", "grant-2", "digest-2", ends=1_500)
    for opened in (journal, disk.open()):
        assert isinstance(opened.admit(fresh, Place("A", 10), now=1_100), Go)
        assert opened.admit(ahead, GRANTED, now=1_100) is None


def test_the_latest_place_counts_whatever_is_forgotten_after_it() -> None:
    journal = void(closed(Phase.VOID), replace(ASKED, step="t", ends=5_000), Place("A", 3))
    assert journal.sweep(1_000) == ("s",) and journal.sweep(5_000) == ("t",)
    assert journal.admit(ASKED, GRANTED, now=0) is None


def test_only_the_coordinator_that_speaks_can_grant_anything() -> None:
    journal = Disk().open()
    for stranger in ("B", ""):
        assert journal.admit(ASKED, Place(stranger, 5), now=0) is None
    journal.turn("B")
    assert isinstance(journal.admit(ASKED, Place("B", 1), now=0), Go)
    assert journal.admit(ASKED, GRANTED, now=0) is None


def test_every_coordinator_counts_for_itself() -> None:
    journal = closed(Phase.VOID)
    journal.sweep(1_000)
    journal.turn("B")
    # Another one starts with a clean slate, however early its clock is.
    assert isinstance(journal.admit(ASKED, Place("B", 1), now=0), Go)
    # And an old greeting that arrives late brings nothing back.
    journal.turn("A")
    assert journal.admit(ASKED, GRANTED, now=0) is None


def test_an_undo_counts_before_its_coordinator_is_met() -> None:
    journal = void(Disk().open(), place=Place("B", 9))
    journal.sweep(1_000)
    journal.turn("B")
    assert journal.admit(ASKED, Place("B", 5), now=0) is None
    assert isinstance(journal.admit(ASKED, Place("B", 10), now=0), Go)


def test_the_list_of_coordinators_has_an_end() -> None:
    disk = Disk()
    journal = disk.open()
    for number in range(3 * COORDINATORS):
        journal.turn(f"desk-{number}")
        for at in (2, 1):
            void(journal, place=Place(f"desk-{number}", at))
            journal.sweep(1_000)
    latest = range(2 * COORDINATORS, 3 * COORDINATORS)
    assert disk.kept.over == tuple(Place(f"desk-{number}", 2) for number in latest)


def test_the_one_that_speaks_is_not_forgotten_over_the_others() -> None:
    """Somebody was away while its coordinator began anew many times. Each has left an undo."""

    disk = Disk()
    journal = void(disk.open())
    journal.sweep(1_000)
    for number in range(2 * COORDINATORS):
        void(journal, place=Place(f"desk-{number}", 1))
        journal.sweep(1_000)
    assert len(disk.kept.over) == COORDINATORS and disk.kept.over[-1] == WANTED_BACK
    assert journal.admit(ASKED, GRANTED, now=0) is None


# -- damage -------------------------------------------------------------------


def test_damage_is_remembered_like_everything_else() -> None:
    entry = Entry("s", "grant-1", "digest-1", 1_000, Phase.VOID, WANTED_BACK)
    kept = Kept(damaged=True).after(Change("A", 0, put=entry))
    assert kept.damaged and Journal(kept).damaged


def test_after_damage_nothing_counts_that_may_have_been_known() -> None:
    disk = Disk(Kept(forgotten=1_000, damaged=True))
    journal = disk.open()
    later = replace(ASKED, ends=1_001)
    # Whoever is met first may have granted what was lost.
    journal.turn("A")
    for opened in (journal, disk.open()):
        assert opened.admit(ASKED, GRANTED, now=0) is None
        assert isinstance(opened.admit(later, GRANTED, now=0), Go)
    # The next one has not.
    journal.turn("B")
    assert isinstance(journal.admit(ASKED, Place("B", 1), now=0), Go)


def test_an_undo_of_something_lost_is_not_an_undo_of_nothing() -> None:
    journal = closed(Phase.LOST)
    entry = journal.recall(ASKED, WANTED_BACK)
    assert isinstance(entry, Entry) and entry.phase is Phase.LOST
    # What was known before the damage is known as well as ever.
    disk = Disk()
    closed(Phase.VOID, disk)
    known = Journal(replace(disk.kept, damaged=True)).recall(ASKED, WANTED_BACK)
    assert isinstance(known, Entry) and known.phase is Phase.VOID

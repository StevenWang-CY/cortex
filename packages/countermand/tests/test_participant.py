"""What a participant does with commands, and what it does when it dies over one."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from itertools import count
from pathlib import Path
from typing import Any

import pytest
from room import END, Room, do, step, undo

from countermand.coordinator import LET_GO_AFTER_MS
from countermand.journal import Entry, Inverse, Kept, Phase, Place
from countermand.lab import Crash
from countermand.participant import (
    INVERSE_LIMIT,
    LAST_NUMBER,
    WORD_HOLDS_MS,
    Already,
    Made,
    Ready,
    Refused,
    Standing,
    Stuck,
    Unmade,
    same_moment,
    word_holds,
)

LIMITS = json.loads(Path(__file__).with_name("limits.json").read_text(encoding="utf-8"))["cases"]

# -- dying --------------------------------------------------------------------

BEGUN = Entry("lamp", "grant-1", "digest-1", END, Phase.BEGUN, Place("A", 1), {"mark": "lamp 0"})


def after_a_death(*, made: bool) -> Room:
    """The process died over making a lamp, and nobody has looked yet what became of it."""

    room = Room()
    room.kept = Kept((BEGUN,), epoch="A")
    if made:
        room.things["lamp 0"] = "as made"
        room.labels.add("lamp 0")
    room.wake()
    return room


def test_dying_at_any_point_of_a_do() -> None:
    visited: list[str] = []
    for fatal in count(1):
        room = Room()
        lived = room.live(partial(room.participant.do, do()), fatal)
        visited = list(room.visited)
        # A command to do has one answer, and that is the first.
        assert {body["number"] for body in room.sent} <= {1}, visited
        said = room.says()
        # It says what there is, unless it died before anything was written down.
        true = ("Made", "Unsure") if room.things else ("Unmade",)
        assert said and said[-1] in true or not said and not room.kept.entries, visited
        # The same command again changes nothing, unless it was never written down.
        room.participant.do(do())
        assert room.made == len(room.things) <= 1, visited
        # And an undo leaves nothing behind, for good.
        room.participant.undo(undo())
        assert room.says()[-1] in ("Undone", "Gone", "Nothing") and not room.things, visited
        room.participant.do(do())
        assert not room.things and room.troubles == [], visited
        if lived:
            break
    assert visited == [
        "prepare", "write", "written", "make", "made",
        "write", "written", "write", "written", "send",
    ]


def test_dying_at_any_point_of_an_undo() -> None:
    visited: list[str] = []
    for fatal in count(1):
        room = Room()
        room.participant.do(do())
        room.participant.heard([("lamp", 1)])
        room.says()
        lived = room.live(partial(room.participant.undo, undo()), fatal)
        visited = list(room.visited)
        # Whatever it says now is true.
        assert "Undone" not in room.says() or not room.things, visited
        # Asked again, because nobody answered, it is gone, and says so.
        room.participant.undo(undo())
        assert room.says()[-1] in ("Undone", "Gone"), visited
        assert not room.things and room.phase() == "undone" and room.troubles == [], visited
        if lived:
            break
    assert visited == ["take back", "taken back", "write", "written", "send"]


def test_nothing_that_was_written_down_is_lost_if_nobody_can_look() -> None:
    room = after_a_death(made=True)
    room.fails["find"] = OSError("it is dark")
    room.participant.connected("A")
    assert room.says() == ["Unsure"] and room.kept.entries[0].inverse == BEGUN.inverse
    room.fails.clear()
    room.participant.undo(undo())
    assert room.says() == ["Undone"] and not room.things


def test_dying_while_settling_what_an_earlier_death_left_open() -> None:
    for fatal in count(1):
        room = after_a_death(made=True)
        lived = room.live(partial(room.participant.connected, "A"), fatal)
        assert room.says()[-1] == "Unsure" and room.phase() == "begun"
        # What it has found once it finds again, also after the label has come off.
        room.labels.clear()
        room.participant.undo(undo())
        assert room.says() == ["Undone"] and not room.things
        if lived:
            break
    assert room.visited[:4] == ["find", "write", "written", "send"]


@pytest.mark.parametrize("made", [True, False])
def test_an_undo_may_come_before_anybody_has_looked(made: bool) -> None:
    room = after_a_death(made=made)
    # By its label it can be found, but not taken away.
    taken: list[Any] = []
    real = room.undo
    room.undo = lambda inverse, asked: taken.append(inverse) or real(inverse, asked)  # type: ignore[method-assign,func-returns-value]
    room.participant.undo(undo())
    assert not room.things and room.phase() == ("undone" if made else "failed")
    assert taken == ([{"mark": "lamp 0", "seen": True}] if made else [])
    assert [(b["says"], b["number"]) for b in room.sent] == [("Undone" if made else "Nothing", 2)]


def test_what_an_undo_has_found_is_found_again_the_next_time() -> None:
    room = after_a_death(made=True)
    room.fails["take back"] = PermissionError("locked")
    room.participant.undo(undo())
    # The label comes off, and with it the way in which it was found.
    room.labels.clear()
    room.fails.clear()
    room.participant.undo(undo())
    assert room.says() == ["Stuck", "Undone"] and not room.things


# -- reports ------------------------------------------------------------------


def test_a_report_is_repeated_until_it_is_heard() -> None:
    room = Room()
    room.participant.do(do())
    first = room.sent[-1]
    room.participant.connected("A")
    room.participant.connected("A")
    assert room.sent == [first] * 3
    room.participant.heard([("lamp", 1)])
    room.says()
    room.participant.connected("A")
    assert room.says() == []


@pytest.mark.parametrize(
    "commands",
    [["do"], ["do", "undo"], ["undo"], ["undo", "undo again"], ["do", "undo", "undo again"]],
    ids=", ".join,
)
def test_a_report_is_heard_by_the_number_it_carried(commands: list[str]) -> None:
    room = Room()
    for command in commands:
        if command == "do":
            room.participant.do(do())
        else:
            room.participant.undo(undo(name=command))
        room.participant.heard([(body["step"], body["number"]) for body in room.sent])
    room.says()
    room.participant.connected("A")
    assert room.says() == [] and room.journal.unheard() == ()


def test_a_report_that_cannot_be_sent_keeps_nothing_else_from_happening() -> None:
    room = Room()
    room.fails["send"] = ConnectionError("nobody there")
    room.participant.do(do(step("lamp"), step("chair")))
    assert len(room.things) == 2 and room.troubles == ["nobody there"] * 2
    room.fails.clear()
    room.participant.connected("A")
    assert room.says() == ["Made", "Made"]


def test_the_same_command_twice_has_one_answer() -> None:
    room = Room()
    for _ in range(2):
        room.participant.do(do())
    for _ in range(2):
        room.participant.undo(undo())
    made, made_again, gone, gone_again = room.sent
    assert (made["says"], gone["says"]) == ("Made", "Undone")
    assert made == made_again and gone == gone_again


def test_the_higher_number_is_the_later_word() -> None:
    room = Room()
    room.participant.do(do())
    room.fails["take back"] = PermissionError("locked")
    room.participant.undo(undo())
    room.fails.clear()
    room.participant.undo(undo())
    room.participant.undo(undo(name="undo-2"))
    assert [(b["to"], b["number"], b["says"]) for b in room.sent] == [
        ("grant-1", 1, "Made"),
        ("undo-1", 2, "Stuck"),
        ("undo-1", 3, "Undone"),
        ("undo-2", 4, "Gone"),
    ]
    assert room.sent[-1]["detail"] == "It is gone already"


def test_the_same_obstacle_is_no_news_and_another_one_is() -> None:
    room = Room()
    room.participant.do(do())
    obstacles = ["busy", "busy", "locked", "busy"]
    room.undo = lambda inverse, asked: Stuck(obstacles.pop(0), "")  # type: ignore[method-assign]
    for _ in range(4):
        room.participant.undo(undo())
    assert [(body["number"], body["code"]) for body in room.sent] == [
        (1, ""), (2, "busy"), (2, "busy"), (3, "locked"), (4, "busy"),
    ]


def test_numbers_do_not_run_out() -> None:
    """Even if every attempt comes from another command, the end of the story has one."""

    room = Room()
    room.participant.do(do())
    room.fails["take back"] = PermissionError("locked")
    for attempt in range(2 * LAST_NUMBER):
        room.participant.undo(undo(name=f"undo-{attempt}"))
    room.fails.clear()
    room.participant.undo(undo(name="the last"))
    assert not room.things and room.sent[-1]["says"] == "Undone"
    assert room.sent[-1]["number"] == LAST_NUMBER - 1


def test_numbers_do_not_run_out_after_the_end_of_the_story_either() -> None:
    room = Room()
    room.participant.do(do())
    for attempt in range(2 * LAST_NUMBER):
        room.participant.undo(undo(name=f"undo-{attempt}"))
    assert max(body["number"] for body in room.sent) == LAST_NUMBER - 1


@pytest.mark.parametrize("heard", [True, False])
def test_what_nobody_can_tell_is_reported_once(heard: bool) -> None:
    room = Room()
    room.fails["made"] = OSError("no answer")
    room.participant.do(do())
    room.fails.clear()
    for _ in range(3):
        if heard:
            room.participant.heard([("lamp", 1)])
        room.participant.connected("A")
    assert {(body["says"], body["number"]) for body in room.sent} == {("Unsure", 1)}


@pytest.mark.parametrize("said", [0, 7])
def test_a_report_after_a_death_goes_on_counting(said: int) -> None:
    room = after_a_death(made=True)
    if said:
        room.kept = Kept((replace(BEGUN, said=said),), epoch="A")
        room.wake()
    room.participant.connected("A")
    assert [(body["says"], body["number"]) for body in room.sent] == [("Unsure", said + 1)]


@pytest.mark.parametrize("phase", sorted(set(Phase) - {Phase.BEGUN}))
def test_nobody_looks_for_what_is_known_although_nothing_was_said_of_it(phase: Phase) -> None:
    """The report could not be written down, for example, and then the change was kept for good."""

    room = Room(kept=Kept((replace(BEGUN, phase=phase),), epoch="A"))
    room.participant.connected("A")
    room.participant.do(do())
    assert room.sent == [] and room.troubles == [] and room.phase() == phase
    # Whoever wants it back gets an answer all the same.
    room.participant.undo(undo())
    assert [body["to"] for body in room.sent] == ["undo-1"] and room.troubles == []


def test_a_step_nobody_remembers_has_one_answer() -> None:
    room = Room()
    room.participant.undo(undo())
    room.participant.undo(undo())
    (first, *others) = room.sent
    assert (first["says"], first["number"], first["since"]) == ("Nothing", LAST_NUMBER, None)
    # After the entry is forgotten, the answer is the same to the letter.
    room.wall = END
    room.participant.heard([])
    assert room.phase() is None
    room.participant.undo(undo())
    assert [*others, room.sent[-1]] == [first, first]


def test_a_step_belongs_to_one_permission_and_nothing_is_said_about_another() -> None:
    """Whatever was said could turn out wrong once the first one is forgotten."""

    room = Room()
    room.participant.do(do())
    others = replace(step(), digest="digest-9"), step(grant="grant-9", ends=2 * END)
    for other in others:
        room.participant.do(do(other, at=5))
        room.participant.undo(undo(other, name="undo-9", at=6))
    assert room.says() == ["Made"] and room.phase() == "done" and len(room.things) == 1
    assert room.troubles == []
    room.participant.undo(undo(at=7))
    room.wall = END
    room.participant.connected("A")
    # The step is free again, and a permission that was never used can be.
    for _ in range(2):
        room.participant.do(do(others[1], at=8))
    assert room.says() == ["Undone", "Undone", "Made", "Made"] and room.made == 2


# -- whose is it now? ----------------------------------------------------------


@pytest.mark.parametrize(
    ("asked", "ago", "says"),
    [
        (True, 0, "Undone"),
        (True, WORD_HOLDS_MS - 1, "Undone"),
        (True, WORD_HOLDS_MS, "Left"),
        # The clock was set back since, and nobody can tell how long ago it was.
        (True, -1, "Left"),
        (False, 0, "Left"),
    ],
)
def test_what_somebody_uses_goes_only_if_the_person_has_just_asked(
    asked: bool, ago: int, says: str
) -> None:
    room = Room()
    room.participant.do(do())
    room.things["lamp 0"] = "in use"
    room.wall = 5_000 + ago
    room.participant.undo(undo(asked=asked, since=5_000))
    assert room.says() == ["Made", says] and len(room.things) == (says == "Left")


def test_what_nobody_uses_goes_however_old_the_word_is() -> None:
    room = Room()
    room.participant.do(do())
    room.wall = 9 * WORD_HOLDS_MS
    room.participant.undo(undo())
    assert room.says() == ["Made", "Undone"] and not room.things


def test_what_was_left_stays_left_and_that_is_what_it_says() -> None:
    room = Room()
    room.participant.do(do())
    room.things[next(iter(room.things))] = "changed"
    room.participant.undo(undo())
    room.participant.undo(undo(name="undo-2"))
    assert room.says() == ["Made", "Left", "Left"] and len(room.things) == 1


def test_what_is_kept_for_good_can_no_longer_be_undone() -> None:
    room = Room()
    room.participant.do(do())
    room.participant.release(["lamp", "something else"])
    room.participant.undo(undo())
    assert room.says() == ["Made", "Left"] and len(room.things) == 1


@pytest.mark.parametrize("how", ["somebody else has changed it", "it is kept"])
def test_what_was_left_is_never_said_to_be_nothing(how: str) -> None:
    room = Room()
    room.participant.do(do())
    if how == "it is kept":
        room.participant.release(["lamp"])
    else:
        room.things["lamp 0"] = "changed"
        room.participant.undo(undo())
        room.participant.heard([("lamp", 2)])
    room.says()
    # Its permission is over, and everybody has heard how it ended.
    for wall, name in ((END, "undo-1"), (END, "undo-2"), (LONG_AGO - 1, "undo-3")):
        room.wall = wall
        room.participant.connected("A")
        room.participant.undo(undo(name=name, at=4))
        assert [body["says"] for body in room.sent] == ["Left"]
        room.participant.heard([("lamp", room.sent[-1]["number"])])
        room.says()
    room.wall = LONG_AGO
    room.participant.connected("A")
    assert len(room.journal) == 0 and list(room.things) == ["lamp 0"]


def test_a_moment_is_short_and_does_not_reach_back() -> None:
    assert same_moment(5, 5) and same_moment(5, 10_004)
    assert not same_moment(5, 10_005) and not same_moment(5, 4)


def test_a_word_holds_for_ten_minutes_and_does_not_reach_back() -> None:
    assert word_holds(5, 5) and word_holds(5, 600_004)
    assert not word_holds(5, 600_005) and not word_holds(5, 4)


# -- forgetting ----------------------------------------------------------------


def test_what_is_over_is_forgotten_even_if_nobody_ever_answers() -> None:
    room = Room()
    room.participant.do(do())
    room.participant.undo(undo())
    room.wall = END
    room.participant.connected("A")
    assert room.says()[-1] == "Undone" and len(room.journal) == 0


@pytest.mark.parametrize("what", ["refused", "undone", "undone before it came"])
def test_the_journal_stays_small_on_one_long_connection(what: str) -> None:
    """Nobody confirms anything, and nobody connects anew."""

    room = Room()
    room.closed = Refused("paused", "Not now") if what == "refused" else None
    longest = 0
    for number in range(100):
        room.wall = 1_000 * number
        one = step(f"step-{number}", grant=f"grant-{number}", ends=room.wall + 500)
        if what != "undone before it came":
            room.participant.do(do(one, at=2 * number))
        if what != "refused":
            room.participant.undo(undo(one, name=f"undo-{number}", at=2 * number + 1))
        # The latest report is still there, in case it got lost.
        assert room.journal.unheard()[-1].step == one.step
        longest = max(longest, len(room.journal))
    assert longest == 1 and not room.things


def test_what_nobody_can_tell_is_let_go_like_what_was_made() -> None:
    room = Room()
    room.fails["made"] = OSError("no answer")
    room.participant.do(do())
    room.participant.heard([("lamp", 1)])
    room.wall = END
    room.participant.release(["lamp"])
    assert room.phase() == "left"
    room.wall = LONG_AGO
    room.participant.connected("A")
    assert len(room.journal) == 0


def test_a_permission_that_came_after_its_end_is_not_good_again_if_the_clock_is_set_back() -> None:
    room = Room()
    room.wall = END
    room.participant.do(do())
    room.wall = 0
    room.participant.do(do())
    assert room.says() == [] and room.made == 0
    # Looking can take so long that it ends meanwhile.
    room.during["prepare"] = lambda: setattr(room, "wall", END)
    room.participant.do(do(step("chair"), at=3))
    room.wall = 0
    room.participant.do(do(step("chair"), at=3))
    assert room.says() == [] and room.made == 0
    room.participant.do(do(step("table"), at=4))
    assert room.says() == ["Made"]


def test_more_can_become_known_about_what_stands() -> None:
    room = Room()
    room.participant.do(do(step("lamp"), step("chair")))
    room.participant.undo(undo(step("chair")))
    seen = []

    def better(inverse: Inverse) -> Inverse | None:
        seen.append(inverse["mark"])
        return {**inverse, "corner": "left"}

    room.participant.learn(better)
    entry = room.journal.get("lamp")
    assert seen == ["lamp 0"] and entry is not None and entry.inverse["corner"] == "left"
    written = room.visited.count("write")
    room.participant.learn(lambda inverse: None)
    room.participant.learn(lambda inverse: {**inverse, "corner": "x" * INVERSE_LIMIT})
    assert room.visited.count("write") == written and room.phase() == "done"
    assert not room.troubles


def test_the_clock_may_have_been_wrong() -> None:
    """An hour fast, a change made and undone, and then the clock is set right."""

    room = Room()
    room.wall = ahead = 3_600_000
    wrong = step("lamp", ends=ahead + END)
    room.participant.do(do(wrong, at=1))
    room.participant.undo(undo(wrong, at=2))
    room.wall = ahead + END
    room.participant.connected("A")
    assert room.says() == ["Made", "Undone", "Undone"] and len(room.journal) == 0
    room.wall = 0
    for number in range(3):
        chair = step(f"chair-{number}", grant=f"grant-{number}", ends=room.wall + END)
        room.participant.do(do(chair, at=3 + number))
        assert room.says() == ["Made"]
        room.wall += 60_000
    # What was forgotten is over, although by the clock it is good for an hour.
    room.participant.do(do(wrong, at=1))
    assert room.says() == [] and room.made == 4


def test_an_undo_counts_before_its_coordinator_is_met() -> None:
    room = Room()
    room.wall = END
    room.participant.undo(undo(by="B", at=5))
    room.participant.heard([("lamp", LAST_NUMBER)])
    assert room.says() == ["Nothing"] and len(room.journal) == 0
    room.wall = END - 10
    room.participant.connected("B")
    room.participant.do(do(by="B", at=4))
    assert room.says() == [] and not room.things


def test_an_old_greeting_brings_nothing_back() -> None:
    room = Room()
    room.participant.do(do())
    room.participant.undo(undo())
    room.wall = END
    for epoch in ("A", "B", "A"):
        room.participant.connected(epoch)
    room.wall = 0
    room.says()
    room.participant.do(do())
    assert room.says() == [] and room.made == 1


# -- letting go ------------------------------------------------------------------

LONG_AGO = END + LET_GO_AFTER_MS
"""Since its permission has ended, nobody has said that it is kept, for as long as anybody
could still ask for it."""


def test_what_nobody_can_ask_for_any_more_is_let_go_and_said_to_be_left() -> None:
    room = Room()
    room.participant.do(do())
    room.participant.heard([("lamp", 1)])
    room.wall = LONG_AGO + 1
    room.participant.do(do(step("chair", ends=LONG_AGO + END), at=3))
    entry = room.journal.get("lamp")
    # How to undo it is nobody's business any more.
    assert entry is not None and (entry.phase, dict(entry.inverse), entry.word) == ("left", {}, None)
    room.says()
    for name in ("undo-1", "undo-2"):
        room.participant.undo(undo(name=name, at=4))
        room.participant.heard([("lamp", room.sent[-1]["number"])])
    # That there was nothing would be a lie, and nobody has taken it away.
    assert [(b["says"], b["number"], b["detail"]) for b in room.sent] == [
        ("Left", 2, "It was left as it is"), ("Left", 3, "It was left as it is"),
    ]
    assert sorted(room.things) == ["chair 1", "lamp 0"]
    # It is known for as long again, and then it is over.
    room.wall += LET_GO_AFTER_MS - 1
    room.participant.connected("A")
    assert room.phase() == "left"
    room.wall += 1
    room.participant.connected("A")
    assert room.phase() is None


@pytest.mark.parametrize("ago", [0, LONG_AGO])
def test_nothing_is_let_go_as_long_as_somebody_could_ask(ago: int) -> None:
    room = Room()
    room.participant.do(do())
    room.wall = ago
    room.participant.do(do(step("chair", ends=ago + END), at=3))
    room.participant.undo(undo(at=4))
    assert room.says() == ["Made", "Made", "Undone"] and list(room.things) == ["chair 1"]


def test_only_doing_something_lets_go_of_what_is_old() -> None:
    """Whoever was away for long is greeted first. The undo that has waited comes next."""

    room = Room()
    room.participant.do(do())
    room.wall = 2 * LONG_AGO
    room.participant.connected("A")
    room.participant.heard([("lamp", 1)])
    room.participant.undo(undo(step("something else"), at=4))
    assert room.phase() == "done"
    room.participant.undo(undo(at=5))
    assert room.says()[-1] == "Undone" and not room.things


def test_letting_go_ends_the_story_of_an_undo_that_never_worked() -> None:
    """The same undo gets another answer then, and not the last obstacle for ever."""

    room = Room()
    room.participant.do(do())
    room.fails["take back"] = PermissionError("locked")
    room.participant.undo(undo())
    room.wall = LONG_AGO + 1
    room.participant.do(do(step("chair", ends=LONG_AGO + END), at=3))
    room.participant.undo(undo())
    assert [(b["to"], b["says"], b["number"]) for b in room.sent if b["step"] == "lamp"] == [
        ("grant-1", "Made", 1), ("undo-1", "Stuck", 2), ("undo-1", "Left", 3),
    ]


def test_what_nobody_can_tell_is_let_go_as_well() -> None:
    room = after_a_death(made=True)
    room.participant.connected("A")
    room.wall = LONG_AGO + 1
    room.participant.do(do(step("chair", ends=LONG_AGO + END), at=3))
    assert room.phase() == "left"


# -- forgetting everything -------------------------------------------------------


def test_everything_can_be_forgotten_and_nothing_is_done_again() -> None:
    room = Room()
    room.participant.do(do(step("lamp"), step("chair")))
    room.participant.undo(undo(step("chair")))
    room.participant.undo(undo(step("table")))
    room.says()
    room.participant.forget()
    assert len(room.journal) == 0 and "lamp" not in repr(room.kept)
    # The network has every one of these commands once more, and the permissions are still good.
    room.participant.connected("A")
    for name in ("lamp", "chair", "table"):
        room.participant.do(do(step(name)))
    assert room.says() == [] and list(room.things) == ["lamp 0"]
    room.participant.do(do(step("sofa"), at=3))
    assert room.says() == ["Made"]


def test_some_of_it_can_be_forgotten_and_the_rest_can_still_be_undone() -> None:
    room = Room()
    room.participant.do(do(step("lamp"), step("chair")))
    room.says()
    room.participant.forget(lambda entry: entry.step == "lamp")
    assert [entry.step for entry in room.journal] == ["chair"] and "lamp" not in repr(room.kept)
    room.participant.connected("A")
    assert room.says() == ["Made"], "nobody has said yet that they know of the chair"
    room.participant.do(do(step("lamp")))
    assert room.says() == [] and len(room.things) == 2, "nor is it done again"
    room.participant.undo(undo(step("chair")))
    assert room.says() == ["Undone"] and list(room.things) == ["lamp 0"]


def test_forgetting_waits_its_turn() -> None:
    room = Room()
    room.during["made"] = lambda: room.participant.forget()
    room.participant.do(do())
    assert room.says() == ["Made"] and len(room.journal) == 0 and room.troubles == []


def test_what_cannot_be_forgotten_is_still_known() -> None:
    room = Room()
    room.participant.do(do())
    room.full = True
    room.participant.forget()
    assert room.phase() == "done" and room.troubles == ["disk full"]
    room.full = False
    room.participant.forget()
    room.participant.forget()
    assert len(room.journal) == 0 and room.visited[-2:] == ["write", "written"]


# -- reasons not to ------------------------------------------------------------


def test_a_no_is_an_answer_for_good() -> None:
    room = Room()
    room.closed = Refused("paused", "Not now")
    room.participant.do(do())
    room.closed = None
    room.participant.do(do())
    assert room.says() == ["Refused", "Refused"] and room.made == 0
    room.participant.undo(undo())
    assert (room.sent[-1]["says"], room.phase()) == ("Nothing", "failed")


def test_only_the_coordinator_that_speaks_is_obeyed() -> None:
    room = Room()
    room.participant.do(do(by="B"))
    assert room.says() == [] and room.made == 0
    room.participant.connected("B")
    room.participant.do(do(by="A"))
    assert room.says() == [] and room.made == 0
    room.participant.do(do(by="B"))
    assert room.says() == ["Made"]


def test_a_greeting_that_could_not_be_written_down_still_counts() -> None:
    room = Room()
    room.full = True
    room.participant.connected("B")
    assert room.troubles == ["disk full"] and room.journal.epoch == "A"
    room.full = False
    room.participant.do(do(by="B"))
    assert room.says() == ["Made"] and room.journal.epoch == "B"


def test_a_permission_that_ends_while_looking_is_not_used() -> None:
    room = Room()

    def slowly() -> None:
        room.wall = END

    room.during["prepare"] = slowly
    room.participant.do(do())
    assert room.made == 0 and room.says() == [] and len(room.journal) == 0


# -- how much is remembered -------------------------------------------------------


@pytest.mark.parametrize("case", LIMITS, ids=lambda case: f"{case['times']} times {case['letter']!a}")
def test_nothing_is_made_that_would_take_too_much_to_undo(case: dict[str, Any]) -> None:
    room, made = Room(), []
    much = {"mark": case["letter"] * case["times"]}
    room.prepare = lambda act: Ready(much)  # type: ignore[method-assign]
    room.make = lambda act, inverse, amend: made.append(act) or Made("There", None)  # type: ignore[method-assign,func-returns-value]
    room.participant.do(do())
    expected = ("Made", "") if case["fits"] else ("Refused", "inverse_too_large")
    assert (room.sent[-1]["says"], room.sent[-1]["code"]) == expected
    assert made == (["lamp"] if case["fits"] else [])


def test_what_turns_out_to_take_too_much_is_not_written_down() -> None:
    room = Room()
    make = room.make

    def too_much(act: str, inverse: Any, amend: Callable[[Any], None]) -> Made:
        made = make(act, inverse, amend)
        amend({**inverse, "text": "x" * 20_000})
        return made

    room.make = too_much  # type: ignore[method-assign]
    room.participant.do(do())
    # The effect hears of it, and what it had written down before is enough.
    assert (room.sent[-1]["says"], room.sent[-1]["code"]) == ("Unsure", "interrupted")
    assert "text" not in room.kept.entries[0].inverse
    room.participant.undo(undo())
    assert room.sent[-1]["says"] == "Undone" and not room.things


def test_what_is_found_after_a_death_is_only_kept_if_there_is_room_for_it() -> None:
    room, used = after_a_death(made=True), []
    room.find = lambda inverse: Standing({**inverse, "text": "x" * 20_000})  # type: ignore[method-assign]
    room.undo = lambda inverse, asked: used.append(inverse) or Stuck("busy", "")  # type: ignore[method-assign,func-returns-value]
    for look in (partial(room.participant.connected, "A"), partial(room.participant.undo, undo())):
        look()
        assert room.kept.entries[0].inverse == {"mark": "lamp 0"}
    # For an undo it is there anyway.
    assert room.says() == ["Unsure", "Stuck"] and len(used[0]["text"]) == 20_000


# -- when it cannot be done -------------------------------------------------------


@pytest.mark.parametrize("why", [Already("It is on", {"lamp": 1}), Refused("no_lamp", "There is none")])
def test_what_is_not_made_says_why_and_leaves_nothing_to_undo(why: Already | Refused) -> None:
    room = Room()
    room.prepare = lambda act: why  # type: ignore[method-assign,assignment,return-value]
    room.participant.do(do())
    assert room.made == 0 and room.sent[-1]["detail"] == why.detail
    room.participant.undo(undo())
    assert room.says() == [type(why).__name__, "Nothing"] and room.troubles == []


# -- when something breaks ------------------------------------------------------


def test_an_effect_that_fails_is_never_mistaken_for_one_that_worked() -> None:
    room = Room()
    room.fails["prepare"] = OSError("no door")
    room.participant.do(do(step("lamp")))
    room.fails = {"made": OSError("it fell")}
    room.participant.do(do(step("chair")))
    assert [(b["says"], b["code"]) for b in room.sent] == [
        ("Refused", "cannot_prepare"), ("Unsure", "interrupted"),
    ]
    # Nobody can look either. That is an answer too.
    room.fails = {"find": OSError("it is dark")}
    room.participant.undo(undo(step("chair")))
    assert room.sent[-1]["code"] == "cannot_tell" and len(room.things) == 1
    room.fails.clear()
    room.participant.undo(undo(step("chair")))
    assert room.sent[-1]["says"] == "Undone" and not room.things


@pytest.mark.parametrize(
    ("error", "detail"), [(OSError("no door"), "no door"), (PermissionError(), "PermissionError")]
)
def test_an_error_is_told_by_its_text_or_else_by_its_name(error: Exception, detail: str) -> None:
    room = Room()
    room.fails["prepare"] = error
    room.participant.do(do())
    assert room.sent[-1]["detail"] == detail


def test_what_was_tried_in_vain_is_over() -> None:
    room = Room()
    room.make = lambda act, inverse, amend: Unmade("no_room", "There is no room")  # type: ignore[method-assign]
    room.participant.do(do())
    assert (room.sent[-1]["says"], room.phase()) == ("Unmade", "failed")
    room.wall = END
    room.participant.connected("A")
    assert len(room.journal) == 0


def test_what_was_never_made_is_not_said_to_be_gone() -> None:
    room = Room()
    room.fails["make"] = OSError("it slipped")
    room.participant.do(do())
    for name in ("undo-1", "undo-2"):
        room.participant.undo(undo(name=name))
    assert room.says() == ["Unsure", "Nothing", "Nothing"] and room.phase() == "failed"


def test_a_full_disk_promises_nothing() -> None:
    room = Room()
    room.full = True
    room.participant.do(do())
    room.participant.undo(undo())
    assert room.made == 0 and room.says() == [] and room.troubles == ["disk full"] * 2
    room.full = False
    room.participant.do(do())
    assert room.says() == ["Made"]


def test_a_disk_that_fills_up_in_the_middle_loses_nothing() -> None:
    room = Room()

    def fill() -> None:
        room.full = True

    room.during["made"] = fill
    room.participant.do(do())
    assert room.says() == [] and len(room.things) == 1
    room.full = False
    # Asked for the same again, it looks what became of the first time.
    room.participant.do(do())
    assert room.says() == ["Unsure"] and room.made == 1


def test_lost_memory_is_no_reason_to_claim_that_nothing_was_there() -> None:
    room = Room()
    room.participant.do(do())
    room.kept = Kept(forgotten=END, damaged=True)
    room.says()
    for name in ("undo-1", "undo-2"):
        for _ in range(2):
            room.wake()
            room.participant.connected("A")
            room.participant.do(do())
            room.participant.undo(undo(name=name))
            assert (room.sent[-1]["code"], room.sent[-1]["number"]) == ("memory_lost", 1)
    assert set(room.says()) == {"Stuck"} and len(room.things) == 1


def test_what_is_remembered_is_known_although_something_else_was_lost() -> None:
    room = Room()
    room.participant.undo(undo())
    room.kept = replace(room.kept, damaged=True)
    room.wake()
    room.participant.undo(undo(name="undo-2"))
    assert room.says() == ["Nothing", "Nothing"]


def test_a_guess_is_never_taken_for_an_answer_that_was_given_before() -> None:
    """First nobody can look, and then nobody can remember. Those are two answers."""

    room = after_a_death(made=True)
    room.fails["find"] = OSError("it is dark")
    room.participant.undo(undo())
    room.kept = Kept(forgotten=END, epoch="A", damaged=True)
    room.wake()
    room.participant.undo(undo())
    assert [(b["code"], b["number"]) for b in room.sent] == [("cannot_tell", 2), ("memory_lost", 1)]


# -- one at a time ----------------------------------------------------------------


@pytest.mark.parametrize("where", ["prepare", "made", "written", "send"])
def test_what_arrives_in_the_middle_waits_its_turn(where: str) -> None:
    room = Room()
    room.during[where] = lambda: room.participant.undo(undo())
    room.participant.do(do())
    assert room.says() == ["Made", "Undone"] and not room.things and room.troubles == []


def test_a_death_does_not_keep_the_line_waiting() -> None:
    room = Room()

    def pull_the_plug() -> None:
        raise Crash

    room.during["prepare"] = pull_the_plug
    with pytest.raises(Crash):
        room.participant.do(do(step("lamp")))
    room.participant.do(do(step("chair")))
    assert room.says() == ["Made"]

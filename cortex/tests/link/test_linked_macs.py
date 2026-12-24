"""Ordinary and less ordinary days of two or three linked Macs, told in full.

The simulator looks for trouble at random. These are the scenes a person would
describe, played by the same nodes and the same relay in a calm world.
"""

from __future__ import annotations

import copy
from typing import Any
from unittest.mock import patch

import pytest

from cortex.link import shared_json
from cortex.link.books import (
    CHECKPOINT_EVERY,
    GREET_AGAIN_MS,
    forget_everything_without_keys,
    forget_without_keys,
    known_without_keys,
)
from cortex.link.node import READING_MS
from cortex.link.outcome import Changed, FloorMoved, Instant, Left
from cortex.link.relay import FLOOR_MS, HEAD_MS
from cortex.link.shared import (
    DAY_MS,
    HOUR_MS,
    INTERRUPTIONS,
    MONEY,
    Pause,
    Shared,
    Written,
)
from cortex.tests.simulation.calm import Calm
from cortex.tests.simulation.macs import LIMITS, REQUEST_CEILING

MINUTE = 60_000


def test_the_floor_follows_the_person() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "" and macs.speak("mac2") == "elsewhere"
    macs.wait(30_000)
    macs.sit_down("mac2")
    assert macs.speak("mac2") == "" and macs.speak("mac1") == "elsewhere"


def test_an_answer_from_before_stepping_back_changes_nothing() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.wait(40_000)
    macs.world.pass_time(10_000)
    macs._sit_down("mac2")()  # asks for the floor
    macs._tick("mac1")()  # asks to keep it, not knowing
    arrive = {flight.source: flight for flight in macs.world.arrivals()}
    macs._arrive(arrive["mac2"])()  # the relay asks mac1 to step back ...
    macs._arrive(arrive["mac1"])()  # ... and then still answers its request
    for _ in range(2):
        first = next(f for f in macs.world.arrivals() if f.target == "mac1")
        macs._arrive(first)()
    assert not macs.node("mac1").floor.held(macs.now("mac1").steady_ms)
    macs.deliver()
    assert macs.speak("mac2") == "" and macs.speak("mac1") == "elsewhere"


@pytest.mark.parametrize("favourite", ["mac1", "mac2", "relay", "nobody"])
def test_two_macs_that_want_a_free_floor_settle_it_quickly(favourite: str) -> None:
    """Whoever's letters are always the fastest, the talking ends."""

    macs = Calm()
    macs.sit_down("mac1")
    macs.world.pass_time(12_000)
    macs._sit_down("mac2")()
    delivered = 0
    while arrivals := macs.world.arrivals():
        ends = [(f.source, f.target) for f in arrivals]
        quick = [f for f, pair in zip(arrivals, ends, strict=True) if favourite in pair]
        macs._arrive((quick or arrivals)[0])()
        macs.check()
        delivered += 1
        assert delivered < 30, "they pass the floor back and forth without end"
    assert macs.speak("mac2") == ""


def test_a_new_process_does_not_go_by_what_the_greeting_says_about_the_floor() -> None:
    """The greeting names it as the holder. For how long, it does not know."""

    macs = Calm()
    macs.sit_down("mac1")
    left = macs.relay._floor["until"] - macs._relay_wall()
    macs.world.pass_time(left - 5_000)
    macs._die("mac1")()
    macs.dial("mac1")
    macs._part("mac1")()
    macs.world.pass_time(10_000)
    macs.sit_down("mac2")
    assert macs.speak("mac2") == "" and macs.speak("mac1") == "out of touch"


def test_a_mac_that_slept_hears_in_the_greeting_that_the_floor_has_moved() -> None:
    """What it was showing when the lid closed has to go."""

    macs = Calm()
    macs.sit_down("mac1")
    assert macs.speak("mac1") == ""
    macs._close_lid("mac1", warned=False)()
    macs._hang_up("mac1")
    macs.world.pass_time(10 * MINUTE)
    macs.sit_down("mac2")
    macs.news.clear()
    macs._open_lid("mac1")()
    macs.dial("mac1")
    assert ("mac1", FloorMoved(macs.node("mac2").mac)) in macs.news


def test_a_mac_out_of_touch_hears_when_its_turn_is_over() -> None:
    """Whatever it still shows has to go: somebody else may be speaking now."""

    macs = Calm()
    macs.sit_down("mac1")
    macs._part("mac1")()
    macs.news.clear()
    macs.world.pass_time(FLOOR_MS)
    for _ in range(3):
        macs._tick("mac1")()
    assert macs.news == [("mac1", FloorMoved(None))]


def test_reading_without_touching_anything_keeps_the_floor() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.wait(READING_MS - 5 * MINUTE)
    assert macs.speak("mac1") == ""
    macs.wait(8 * MINUTE)
    assert macs.speak("mac1") == "elsewhere", "nobody has touched it for half an hour"


def test_closing_the_lid_gives_everything_back_at_once() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    for _ in range(2):
        assert macs.speak("mac1") == ""
    macs.do("mac1", lambda node, now: node.going_to_sleep(now))
    macs._close_lid("mac1", warned=False)()
    macs.sit_down("mac2")
    # Two of the three in this hour are used up, wherever that was.
    assert macs.speak("mac2") == ""
    assert macs.speak("mac2") == "enough"
    macs.wait(HOUR_MS + 2 * MINUTE, awake=("mac2",))
    macs.sit_down("mac2")
    assert [macs.speak("mac2") for _ in range(4)] == ["", "", "", "enough"]


def test_a_mac_that_wakes_up_does_not_go_on_where_it_stopped() -> None:
    """The lid closed without a word, and another Mac was used meanwhile."""

    macs = Calm()
    macs.sit_down("mac1")
    macs._close_lid("mac1", warned=False)()
    macs.wait(10 * MINUTE, awake=("mac2",))
    macs.sit_down("mac2")
    assert macs.speak("mac2") == ""
    macs._open_lid("mac1")()
    assert not macs.node("mac1").floor.held(macs.now("mac1").steady_ms)
    assert macs.speak("mac1") == "elsewhere"


def test_a_mac_falling_asleep_asks_for_nothing_more() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.going_to_sleep(now))
    before = len([note for note in macs.world.notes if note.who == "mac1" and note.kind == "send"])
    macs.sit_down("mac1")
    macs.wait(30_000)
    after = len([note for note in macs.world.notes if note.who == "mac1" and note.kind == "send"])
    assert before == after
    macs.node("mac1").woke()
    macs.sit_down("mac1")
    assert macs.speak("mac1") == ""


def test_a_mac_that_vanishes_takes_little_with_it() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    assert macs.speak("mac1") == ""
    macs._part("mac1")()
    macs.sit_down("mac2")
    assert macs.speak("mac2") == "elsewhere", "the grant may still be believed over there"
    macs.wait(FLOOR_MS + 15_000, awake=("mac2",))
    macs.sit_down("mac2")
    macs.wait(12_000, awake=("mac2",))
    # One was used, one more may have been used out of sight. The third is free.
    assert macs.speak("mac2") == "" and macs.speak("mac2") == "enough"
    macs.wait(HOUR_MS + 5 * MINUTE, awake=("mac2",))
    macs.sit_down("mac2")
    macs.wait(12_000, awake=("mac2",))
    assert [macs.speak("mac2") for _ in range(4)] == ["", "", "", "enough"]


@pytest.mark.parametrize(("alone", "answers"), [("quiet", {"out of touch"}), ("share", {"", "enough"})])
def test_out_of_touch(alone: str, answers: set[str]) -> None:
    macs = Calm(alone=alone)
    macs.wait(20_000)
    macs._part("mac1")()
    macs._part("mac2")()
    macs.wait(FLOOR_MS)
    macs.sit_down("mac2")
    assert {macs.speak("mac2") for _ in range(3)} == answers


def test_a_mac_nobody_is_at_keeps_one_step_and_not_all_it_used() -> None:
    macs = Calm(alone="share")
    macs.sit_down("mac1")
    macs.wait(12_000)
    assert [macs.speak("mac1") for _ in range(2)] == ["", ""]
    macs.do("mac1", lambda node, now: node.going_to_sleep(now))
    macs._close_lid("mac1", warned=False)()
    macs.wait(HOUR_MS + 5 * MINUTE, awake=("mac2",))
    macs.sit_down("mac2")
    macs.wait(12_000, awake=("mac2",))
    assert [macs.speak("mac2") for _ in range(3)] == ["", "", "enough"]


def test_what_there_is_for_one_lies_with_the_mac_the_person_was_at_last() -> None:
    """Three Macs that may speak out of touch, and one interruption an hour for all of them."""

    macs = Calm(3, alone="share")
    macs.do("mac1", lambda node, now: node.set_limits({INTERRUPTIONS: 1}, now))

    def in_hand() -> dict[str, int]:
        return {name: macs.node(name).purses[INTERRUPTIONS].units for name in macs.names}

    for name in macs.names:
        macs.sit_down(name)
        macs.wait(FLOOR_MS + 20_000)
        assert in_hand() == {other: int(other == name) for other in macs.names}
    # Nobody has touched it for a day. Then it lays nothing by either.
    macs.wait(DAY_MS + MINUTE)
    assert in_hand() == dict.fromkeys(macs.names, 0)
    # If there is enough for everybody, everybody has one in hand.
    macs.do("mac1", lambda node, now: node.set_limits({INTERRUPTIONS: 3, MONEY: 10_000_000}, now))
    for name in macs.names:
        macs.sit_down(name)
    macs.wait(FLOOR_MS + 20_000)
    assert in_hand() == dict.fromkeys(macs.names, 1)


def test_a_pause_reaches_every_mac_and_so_does_its_end() -> None:
    macs = Calm(3)
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.pause("p", Pause("pause", now.wall_ms, by="a"), now))
    assert [macs.speak(name) for name in macs.names] == ["paused"] * 3
    macs.do("mac3", lambda node, now: node.resume(now))
    macs.sit_down("mac1")
    assert macs.speak("mac1") == ""


def test_while_it_is_only_to_be_quiet_the_floor_follows_the_person_all_the_same() -> None:
    """Nobody is spoken to then. But where they left off goes with them as at any other time, and as
    soon as it is over the Mac they are at may speak."""

    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac2", lambda node, now: node.pause(
        "q", Pause("quiet", now.wall_ms, now.wall_ms + 15 * MINUTE), now
    ))  # fmt: skip
    macs.wait(2 * FLOOR_MS)
    for here, there in (("mac1", "mac2"), ("mac2", "mac1")):
        macs.wait(12_000)
        macs.sit_down(here)
        assert macs.node(here).floor.held(macs.now(here).steady_ms)
        assert macs.speak(here) == macs.speak(there) == "paused"
        macs.do(here, lambda node, now, here=here: node.left_off({"open at": here}, now))
        offer = macs.node(there).offered(macs.now(there))
        assert offer is not None and offer.workspace == {"open at": here}
    macs.wait(15 * MINUTE)
    assert macs.speak("mac2") == "" and macs.speak("mac1") == "elsewhere"


@pytest.mark.parametrize("kind", ["pause", "day"])
def test_in_a_pause_no_mac_has_the_floor_and_none_tells_what_is_open(kind: str) -> None:
    """Nothing is measured then, so nobody knows where the person is."""

    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.left_off({"open": "before"}, now))
    macs.do("mac2", lambda node, now: node.pause("p", Pause(kind, now.wall_ms), now))
    macs.wait(FLOOR_MS)
    assert not any(macs.node(name).floor.held(macs.now(name).steady_ms) for name in macs.names)
    macs.do("mac1", lambda node, now: node.left_off({"open": "meanwhile"}, now))
    offer = macs.node("mac2").offered(macs.now("mac2"))
    assert offer is not None and offer.workspace == {"open": "before"}


def test_a_pause_made_elsewhere_at_the_same_moment_stands() -> None:
    macs = Calm()
    macs.do("mac1", lambda node, now: node.pause("p1", Pause("pause", now.wall_ms), now))
    macs._part("mac2")()
    macs.do("mac2", lambda node, now: node.pause("p2", Pause("pause", now.wall_ms), now))
    macs.do("mac1", lambda node, now: node.resume(now))
    assert macs.speak("mac1") != "paused"
    macs._rejoin("mac2")()
    macs.dial("mac2")
    assert macs.speak("mac1") == macs.speak("mac2") == "paused"


def test_money_is_never_spent_twice() -> None:
    macs = Calm(alone="share")
    macs.sit_down("mac1")
    macs._part("mac2")()

    paid = {"mac1": 0, "mac2": 0}
    for name in ("mac1", "mac2", "mac1", "mac2", "mac1", "mac2"):
        granted = []

        def ask(node: Any, now: Any, granted: list[bool] = granted) -> Any:
            yes, outcome = node.reserve(REQUEST_CEILING, now)
            granted.append(yes)
            return outcome

        macs.do(name, ask)
        if granted[0]:
            macs.do(name, lambda node, now: node.settle(REQUEST_CEILING, REQUEST_CEILING, now))
            paid[name] += REQUEST_CEILING
    assert 0 < paid["mac2"] and sum(paid.values()) <= LIMITS[MONEY]
    macs._rejoin("mac2")()
    macs.dial("mac2")
    assert macs.node("mac1").state.spent_since(0) == sum(paid.values())


def test_a_higher_limit_counts_as_soon_as_it_is_heard() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    assert [macs.speak("mac1") for _ in range(4)][-1] == "enough"
    macs.deeds.most_allowed = 5
    macs.do("mac2", lambda node, now: node.set_limits({INTERRUPTIONS: 5}, now))
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", "enough"]
    macs.do("mac2", lambda node, now: node.set_limits({INTERRUPTIONS: None}, now))
    macs.deeds.most_allowed = 99
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", ""]


def test_where_the_person_left_off_is_news_for_one_day() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.left_off({"goal": "parser"}, now))
    offer = macs.node("mac2").offered(macs.now("mac2"))
    assert offer is not None and offer.workspace == {"goal": "parser"}
    assert macs.node("mac1").offered(macs.now("mac1")) is None
    assert "parser" not in str(macs.relay_disk)

    macs.do("mac1", lambda node, now: node.left_off(None, now))
    assert macs.node("mac2").offered(macs.now("mac2")) is None
    assert "head" not in macs.relay_disk

    macs.do("mac1", lambda node, now: node.left_off({"goal": "docs"}, now))
    macs._hang_up("mac2")
    macs.world.pass_time(HEAD_MS)
    assert macs.node("mac2").offered(macs.now("mac2")) is None
    macs.dial("mac2")
    assert "head" not in macs.relay_disk


def test_what_is_left_open_after_everything_was_erased_is_news_also_by_a_clock_that_is_behind() -> None:
    macs = Calm()
    macs.world.machines["mac2"].offset_ms = -4 * MINUTE
    macs.do("mac1", lambda node, now: node.forget_everything(now))
    macs.sit_down("mac2")
    macs.do("mac2", lambda node, now: node.left_off({"goal": "parser"}, now))
    offer = macs.node("mac1").offered(macs.now("mac1"))
    assert offer is not None and offer.workspace == {"goal": "parser"}


@pytest.mark.parametrize("out_of_touch", [False, True])
def test_when_everything_is_erased_the_relay_keeps_no_offer_of_a_mac_that_is_away(out_of_touch: bool) -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.left_off({"goal": "parser"}, now))
    macs._hang_up("mac1")
    if out_of_touch:
        macs._hang_up("mac2")
    macs.do("mac2", lambda node, now: node.forget_everything(now))
    assert macs.node("mac2").offered(macs.now("mac2")) is None
    if out_of_touch:
        assert "head" in macs.relay_disk, "nobody could tell the relay"
        macs.dial("mac2")
        assert macs.node("mac2").offered(macs.now("mac2")) is None
    assert "head" not in macs.relay_disk
    # What somebody leaves open after that is news again.
    macs.world.pass_time(1_000)
    macs.dial("mac1")
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.left_off({"goal": "docs"}, now))
    offer = macs.node("mac2").offered(macs.now("mac2"))
    assert offer is not None and offer.workspace == {"goal": "docs"}


def test_only_the_mac_in_use_may_say_where_the_person_left_off() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac2", lambda node, now: node.left_off({"goal": "old"}, now))
    assert "head" not in macs.relay_disk
    # A Mac that slept through the end of its grant still believes it. The
    # relay does not.
    stale = {"op": "head", "token": 0, "epoch": 1, "box": "aa", "sig": "bb"}
    line = macs.macs["mac2"].line
    answer = macs.relay.receive(line, stale, 1_900_000_000_000 + macs.world.now)
    assert answer.send[0][1].get("why") == "stale" and "head" not in macs.relay_disk


def test_unlinking_a_mac_shuts_it_out() -> None:
    macs = Calm(3)
    gone = macs.node("mac2").mac
    old_keys = macs.node("mac2").replica.keyring

    macs.do("mac1", lambda node, now: node.unlink(gone))
    assert macs.troubles("mac2") == ["unlinked"] and macs.macs["mac2"].line is None
    at = macs.node("mac1").replica.clock.stamp(macs.now("mac1").wall_ms)
    macs.do("mac1", lambda node, now: node.share(Shared(goal=Written("new plan", at)), now))
    assert macs.node("mac3").state.goal.value == "new plan"
    assert macs.node("mac3").replica.keyring.epoch == 2 and old_keys.epoch == 1
    # Coming back later it hears it again, with the proof.
    macs.dial("mac2")
    assert macs.troubles("mac2") == ["unlinked", "unlinked"]
    assert macs.node("mac2").state.goal is None


def test_unlinking_waits_for_the_relay_and_survives_a_restart() -> None:
    macs = Calm(3)
    gone = macs.node("mac2").mac
    macs._part("mac1")()
    macs.do("mac1", lambda node, now: node.unlink(gone))
    assert macs.node("mac1").unlinking == {gone} and gone in macs.node("mac3").macs
    macs._restart("mac1")()
    macs._rejoin("mac1")()
    macs._goal("mac2")()  # its log grows meanwhile, which mac1 cannot know
    macs.deliver()
    macs.dial("mac1")
    assert macs.troubles("mac2") == ["unlinked"] and not macs.node("mac1").unlinking
    assert macs.node("mac1").macs == macs.node("mac3").macs
    assert gone not in macs.node("mac3").macs


def test_what_a_mac_wrote_while_it_belonged_still_counts() -> None:
    macs = Calm(3)
    gone = macs.node("mac2").mac
    macs._part("mac3")()
    macs.do("mac2", lambda node, now: node.pause("p", Pause("pause", now.wall_ms), now))
    macs.do("mac1", lambda node, now: node.unlink(gone))
    macs._rejoin("mac3")()
    macs.dial("mac3")
    assert "p" in macs.node("mac3").state.pauses and not macs.troubles("mac3")
    assert macs.node("mac3").state == macs.node("mac1").state


def test_nothing_counts_that_was_written_in_its_name_afterwards() -> None:
    """Whoever has the lost Mac may also have the relay."""

    macs = Calm(3)
    lost = macs.node("mac2")
    macs._part("mac2")()
    macs.do("mac1", lambda node, now: node.unlink(lost.mac))
    late = lost.replica.compose(Shared(forgotten={(1, 2): 3}), lost.stamp(macs.now("mac2")))
    letter = {"op": "entries", "entries": [late.to_json()], "more": False, "n": None}
    macs.do("mac3", lambda node, now: node.receive(letter, now))
    assert macs.troubles("mac3") == ["broken entry"]
    assert not macs.node("mac3").state.forgotten


def test_somebody_shut_out_while_speaking_is_waited_for() -> None:
    macs = Calm(3)
    macs.wait(12_000)
    macs.sit_down("mac2")
    macs._part("mac2")()  # still believes it has the floor, and will not hear the news
    gone = macs.node("mac2").mac
    macs.do("mac1", lambda node, now: node.unlink(gone))
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "elsewhere" and macs.speak("mac2") == ""
    macs.wait(FLOOR_MS + 15_000, awake=("mac1", "mac3"))
    macs.sit_down("mac1")
    macs.wait(12_000, awake=("mac1", "mac3"))
    # The one of three that it held is still its own, wherever it is now.
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", "enough"]


def test_whoever_says_goodbye_is_shown_out_by_the_next_one() -> None:
    macs = Calm(3)
    macs.wait(12_000)
    macs.sit_down("mac2")
    macs._part("mac1")()
    macs._part("mac3")()
    leaver = macs.node("mac2")
    macs.do("mac2", lambda node, now: node.leave(now))
    assert ("mac2", Left()) in macs.news and not leaver.floor.held(macs.now("mac2").steady_ms)
    macs._hang_up("mac2")
    assert leaver.mac in macs.relay._roster.cards, "nobody was there to do it"
    macs._rejoin("mac3")()
    macs.dial("mac3")
    assert leaver.mac not in macs.node("mac3").macs
    assert macs.node("mac3").replica.keyring.epoch == 2 and leaver.replica.keyring.epoch == 1
    macs._rejoin("mac1")()
    macs.dial("mac1")
    assert macs.node("mac1").macs == macs.node("mac3").macs


def test_whoever_says_goodbye_still_asks_for_what_it_lacks() -> None:
    """It cannot write its farewell before it has read its own log back."""

    macs = Calm()
    macs._restore("mac1")()  # makes the backup
    macs._goal("mac1")()
    macs.deliver()
    macs._restore("mac1")()  # goes back to it
    macs._dial("mac1")()
    while not (answers := [f for f in macs.world.arrivals() if f.label == "entries"]):
        macs._arrive(macs.world.arrivals()[0])()
    macs.world.in_flight.remove(answers[0])  # the relay had just lost it, in a power cut
    macs.deliver()
    macs._say_goodbye("mac1")()
    macs.deliver()
    assert ("mac1", Left()) not in macs.news
    macs.wait(MINUTE, awake=("mac1", "mac2"))
    assert ("mac1", Left()) in macs.news and list(macs.node("mac2").macs) == [macs.node("mac2").mac]


def test_the_last_one_to_leave_takes_the_link_with_it() -> None:
    macs = Calm()
    macs._goal("mac1")()
    macs.deliver()
    macs.do("mac2", lambda node, now: node.leave(now))
    assert macs.node("mac1").macs == {macs.node("mac1").mac}
    macs._part("mac1")()
    macs.do("mac1", lambda node, now: node.leave(now))
    assert ("mac1", Left()) not in macs.news
    macs._rejoin("mac1")()
    macs.dial("mac1")
    assert ("mac1", Left()) in macs.news and macs.relay_disk == {}


def test_a_new_mac_gets_everything_there_is() -> None:
    macs = Calm()
    macs._goal("mac1")()
    macs._let_in("mac1")()
    macs.deliver()
    macs._welcome_guests("mac1", frozenset(macs.node("mac1").macs))
    macs.dial("mac3")
    assert macs.node("mac3").state == macs.node("mac1").state
    macs._goal("mac3")()
    macs.deliver()
    assert macs.node("mac2").state == macs.node("mac3").state and not macs.troubles("mac2")


def test_a_mac_that_never_speaks_keeps_the_others_quiet_but_takes_no_share() -> None:
    macs = Calm()
    macs.node("mac1").speaks = False
    macs.sit_down("mac1")
    assert (macs.speak("mac1"), macs.speak("mac2")) == ("silent", "elsewhere")
    macs.wait(12_000)
    macs.sit_down("mac2")
    assert [macs.speak("mac2") for _ in range(4)] == ["", "", "", "enough"]


def test_a_mac_back_from_a_long_holiday_starts_from_a_summary() -> None:
    macs = Calm(3, short_logs=True)
    macs._part("mac3")()
    for number in range(12):
        macs._goal("mac1" if number % 2 else "mac2")()
        macs.wait(4 * MINUTE, awake=("mac1", "mac2"))
    assert macs.relay_disk["base"], "old entries should have been dropped"
    kept = [key for key in macs.relay_disk if key.startswith("entry/")]
    assert len(kept) < 12
    macs._goal("mac3")()
    macs._rejoin("mac3")()
    macs.dial("mac3")
    macs.wait(20_000)
    states = [macs.node(name).state for name in macs.names]
    assert states[0] == states[1] == states[2]
    assert all(macs.node(name).unsent == 0 for name in macs.names)
    assert not macs.troubles("mac3")


def _away_with_a_summary_of_its_own() -> tuple[Calm, str]:
    """A Mac that dropped its first entries for its own summary, and nobody has heard a word
    of it. Meanwhile the others have summed up without it, so it will have to start over."""

    macs = Calm(3, short_logs=True)
    # The Mac whose name comes first sums up for all.
    away, *others = sorted(macs.names, key=lambda name: macs.node(name).mac)
    macs._forbid(away)()
    macs._goal(away)()
    macs._forget_everything(away)()
    macs._tick(away)()
    assert any(entry.covers for entry in macs.node(away).books._log.values())
    macs._part(away)()
    for number in range(12):
        macs._goal(others[number % 2])()
        macs.wait(4 * MINUTE, awake=tuple(others))
    assert macs.relay_disk["base"], "old entries should have been dropped"
    macs._rejoin(away)()
    return macs, away


def test_starting_over_takes_nothing_from_a_mac_that_it_had_summed_up_itself() -> None:
    macs, away = _away_with_a_summary_of_its_own()
    macs.dial(away)
    macs.wait(20_000)
    for name in macs.names:
        assert macs.node(name).state.withdrawals("handoff") == {"w1"}
        assert macs.node(name).unsent == 0 and not macs.troubles(name)


def test_what_was_handed_in_is_not_handed_in_again_on_the_same_line() -> None:
    """They go on working while their Mac still reads its own log back."""

    macs, away = _away_with_a_summary_of_its_own()
    macs._dial(away)()
    while not any(flight.source == away and flight.label == "fetch" for flight in macs.world.in_flight):
        macs._arrive(macs.world.arrivals()[0])()
    for _ in range(3):
        macs._forbid(away)()  # told at once, right behind the question
    macs.deliver()  # and the relay refuses nothing
    macs.wait(20_000)
    states = [macs.node(name).state for name in macs.names]
    assert states[0] == states[1] == states[2] and macs.node(away).unsent == 0
    assert len(states[0].withdrawals("handoff")) == 4


@pytest.mark.parametrize("dies", [False, True])
def test_reading_its_own_log_back_can_be_interrupted(dies: bool) -> None:
    macs, away = _away_with_a_summary_of_its_own()
    for _ in range(40):
        # Every few letters the line is cut, or the process dies.
        if macs.macs[away].line is None:
            macs._dial(away)()
        for flight in macs.world.arrivals()[:7]:
            if flight in macs.world.arrivals():
                macs._arrive(flight)()
        if dies:
            macs._die(away)()
        else:
            macs._part(away)()
            macs._rejoin(away)()
        macs._forbid(away)()
    macs._dial(away)()
    macs.deliver()
    macs.wait(40_000)
    states = [macs.node(name).state for name in macs.names]
    assert states[0] == states[1] == states[2] and macs.node(away).unsent == 0
    assert len(states[0].withdrawals("handoff")) == 41


def test_a_pause_lifted_long_ago_does_not_come_back() -> None:
    """Lifted on a train, and nobody was back for a month.

    One Mac sums up what it knows while the news of the resume is still on its
    way to it. The other has forgotten by then that there ever was a pause.
    """

    macs = Calm(short_logs=True)
    # The Mac whose name comes first sums up for all.
    here, away = sorted(macs.names, key=lambda name: macs.node(name).mac)
    macs.do(here, lambda node, now: node.pause("p", Pause("pause", now.wall_ms), now))
    macs._part(away)()
    macs._resume(away)()
    macs.world.pass_time(32 * DAY_MS)
    macs.dial(here)
    for _ in range(8):
        macs._goal(here)()
    macs.deliver()

    macs._rejoin(away)()
    macs._dial(away)()
    for _ in range(5):
        while waiting := [flight for flight in macs.world.arrivals() if flight.target != here]:
            macs._arrive(waiting[0])()
        macs._goal(here)()
    assert not macs.node(away).state.pauses, "it has forgotten that there ever was one"
    macs._tick(here)()
    macs.deliver()
    macs.wait(20_000)
    assert "covers" in macs.relay_disk
    assert not macs.node(here).state.standing() and not macs.node(away).state.standing()


def works(macs: Calm, name: str, goal: str) -> int:
    """Somebody names a goal, is there for an hour, and Cortex speaks. Returns since when."""

    began = macs.node(name).state.after_what_is_forgotten(macs.now(name).wall_ms)

    def work(node: Any, now: Any) -> Any:
        return node.share(
            Shared(
                goal=Written(goal, node.stamp(now)), goals={(goal, began): goal},
                sessions={f"{goal} of {name}": {"started_at": began, "ended_at": began + HOUR_MS, "goal": goal}},
                stretches={(node.mac, began): began + HOUR_MS}, marks={(node.mac, began + MINUTE): "suggestion"},
            ),
            now,
        )  # fmt: skip

    macs.do(name, work)
    macs.world.pass_time(HOUR_MS)
    macs.wait(MINUTE)
    return began


def forgets(macs: Calm, name: str, first: int, until: int) -> None:
    macs.do(name, lambda node, now: node.forget(first, until, now)[1])


def what_is_left(macs: Calm, disk: dict[str, Any]) -> str:
    """All that somebody with the keys can read there."""

    return " ".join(repr(there) for there in macs._readable_on(disk, macs.names[0]))


def everywhere(macs: Calm) -> list[dict[str, Any]]:
    return [macs.relay_disk, *(mac.disk for mac in macs.macs.values())]


def test_what_is_forgotten_on_one_mac_is_gone_from_all_and_stays_away() -> None:
    macs = Calm(short_logs=True)
    works(macs, "mac1", "before")
    first = works(macs, "mac1", "private")
    until = works(macs, "mac2", "after")
    before = macs.node("mac1").state
    assert "private" in repr(macs.node("mac2").state)
    forgets(macs, "mac2", first, until)
    assert "private" not in repr(macs.node("mac1").state) + repr(macs.node("mac2").state)
    # Nor can it be read any more in the sealed entries that the Macs and the relay keep.
    macs.wait(20_000)
    for disk in everywhere(macs):
        assert "private" not in what_is_left(macs, disk)
    # What lies beside it is as it was.
    left = macs.node("mac1").state
    for part in ("goals", "sessions", "stretches", "marks"):
        was, there = getattr(before, part), getattr(left, part)
        assert len(was) == 3 and there == {name: what for name, what in was.items() if name in there}
        assert len(there) == 2, part
    assert left.goal == before.goal and left == macs.node("mac2").state


@pytest.mark.parametrize("months", [1, 2, 5])
def test_a_mac_that_comes_back_after_months_brings_nothing_of_a_forgotten_day(months: int) -> None:
    """It had told nobody of that day, and it hears only now that it was to be forgotten."""

    macs = Calm(3, short_logs=True)
    away, *others = macs.names
    macs._part(away)()
    first = macs.now(away).wall_ms
    works(macs, away, "private")
    until = works(macs, others[0], "public")
    forgets(macs, others[1], first, until)
    for _ in range(months):
        macs.world.pass_time(30 * DAY_MS)
        for number in range(12):
            macs._goal(others[number % 2])()
            macs.wait(4 * MINUTE, awake=tuple(others))
    assert macs.relay_disk["base"], "whoever comes back has to start from a summary"
    assert "private" in what_is_left(macs, macs.macs[away].disk)
    macs._rejoin(away)()
    macs.dial(away)
    macs.wait(40_000)
    for disk in everywhere(macs):
        assert "private" not in what_is_left(macs, disk)
    assert len({repr(macs.node(name).state) for name in macs.names}) == 1


def test_two_macs_that_forget_the_same_day_and_the_next_one_at_the_same_time_end_alike() -> None:
    macs = Calm(3)
    days = [works(macs, name, f"day {number}") for number, name in enumerate(("mac1", "mac2", "mac3", "mac1"))]
    for name in macs.names:
        macs._part(name)()
    forgets(macs, "mac1", days[1], days[2])
    forgets(macs, "mac2", days[2], days[3])
    forgets(macs, "mac3", days[1], days[2])
    for name in macs.names:
        macs._rejoin(name)()
        macs.dial(name)
    macs.wait(20_000)
    states = [macs.node(name).state for name in macs.names]
    assert states[0] == states[1] == states[2]
    assert {goal for goal, _ in states[0].goals} == {"day 0", "day 3"}


def test_of_a_day_that_goes_on_what_has_happened_is_forgotten_and_what_comes_is_kept() -> None:
    """Also by a clock that is some minutes behind, and nothing of the time to come."""

    macs = Calm()
    macs.world.machines["mac2"].offset_ms = -4 * MINUTE
    first = works(macs, "mac1", "private")
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.left_off({"n": "private"}, now))
    macs.deliver()
    assert macs.node("mac2").offered(macs.now("mac2")) is not None
    forgets(macs, "mac1", first, first + DAY_MS)
    macs.deliver()
    assert macs.node("mac2").offered(macs.now("mac2")) is None and "head" not in macs.relay_disk
    until = max(until for _, until in macs.node("mac2").state.forgotten)
    assert macs.now("mac1").wall_ms <= until < macs.now("mac1").wall_ms + MINUTE
    macs.wait(30_000)
    assert macs.now("mac2").wall_ms < until, "here it is still earlier than that"
    macs.sit_down("mac2")
    macs.do("mac2", lambda node, now: node.speak("suggestion", now)[1])
    macs.do("mac2", lambda node, now: node.left_off({"n": "new"}, now))
    macs.deliver()
    assert macs.node("mac1").offered(macs.now("mac1")) is not None
    assert len(macs.node("mac1").state.marks) == 1
    # Whoever has it forgotten once more means this as well.
    forgets(macs, "mac2", first, first + DAY_MS)
    assert macs.node("mac1").offered(macs.now("mac1")) is None and not macs.node("mac1").state.marks
    works(macs, "mac1", "later")
    assert {goal for goal, _ in macs.node("mac2").state.goals} == {"later"}


@pytest.mark.parametrize("has_its_keys", [True, False])
def test_a_day_can_be_forgotten_out_of_touch_and_even_without_the_keys(has_its_keys: bool) -> None:
    macs = Calm(short_logs=True)
    mac = macs.macs["mac1"]
    works(macs, "mac1", "before")
    first = works(macs, "mac1", "private, and told")
    macs._part("mac1")()
    works(macs, "mac1", "private, and not told")
    until = works(macs, "mac1", "after")
    if has_its_keys:
        forgets(macs, "mac1", first, until)
    else:
        end, records = forget_without_keys(
            mac.disk, mac.identity.mac, first, until, macs.now("mac1")
        )
        assert end == until and "private" in repr(known_without_keys(mac.disk))
        mac.disk = {key: what for key, what in (mac.disk | records).items() if what is not None}
    assert "private" not in repr(known_without_keys(mac.disk))
    macs._die("mac1")()
    macs._rejoin("mac1")()
    macs.dial("mac1")
    macs.wait(40_000)
    for disk in everywhere(macs):
        assert "private" not in what_is_left(macs, disk)
    here, there = macs.node("mac1").state, macs.node("mac2").state
    assert here == there and {goal for goal, _ in here.goals} == {"before", "after"}


def test_whoever_forgets_a_day_that_has_not_come_erases_nothing_that_happens_then() -> None:
    """A clock was a day ahead, and there it stands on the page. Once the clock is right somebody
    has it forgotten."""

    macs = Calm()
    macs._part("mac1")()
    _set_the_clock(macs, "mac1", DAY_MS)
    macs._name_a_goal("mac1")()
    macs._end_a_session("mac1")()
    tomorrow = macs.now("mac1").wall_ms
    _set_the_clock(macs, "mac1", 0)
    assert macs.node("mac1").state.goals and macs.node("mac1").state.sessions
    forgets(macs, "mac1", tomorrow - MINUTE, tomorrow + DAY_MS)
    assert not macs.node("mac1").state.goals and not macs.node("mac1").state.sessions
    macs._rejoin("mac1")()
    macs.dial("mac1")
    assert not macs.node("mac2").state.forgotten
    macs.world.pass_time(DAY_MS)
    macs.wait(MINUTE)
    works(macs, "mac2", "kept")
    assert {goal for goal, _ in macs.node("mac1").state.goals} == {"kept"}


def test_a_backup_does_not_bring_back_what_was_forgotten_since() -> None:
    macs = Calm(3, short_logs=True)
    restored = macs.names[2]
    macs._end_a_session(restored)()
    macs.deliver()
    macs._restore(restored)()  # makes the backup
    macs._part(restored)()
    macs._forget_everything("mac1")()
    for number in range(12):
        macs._goal(macs.names[number % 2])()
        macs.wait(4 * MINUTE, awake=("mac1", "mac2"))
    assert macs.relay_disk["base"], "old entries should have been dropped"
    macs._restore(restored)()  # goes back to it
    assert macs._sessions_on(macs.macs[restored].disk, restored)
    macs._rejoin(restored)()
    macs.dial(restored)
    macs.wait(20_000)
    assert not macs.node(restored).state.sessions
    assert not macs._sessions_on(macs.macs[restored].disk, restored)


def test_a_mac_that_starts_over_still_knows_what_else_has_to_go() -> None:
    """It forgot a session before anybody had heard of either, and then was away."""

    macs = Calm(3, short_logs=True)
    away, *others = sorted(macs.names, key=lambda name: macs.node(name).mac, reverse=True)
    macs._goal(away)()
    macs.deliver()
    macs._end_a_session(away)()
    macs._forget_everything(away)()
    macs._part(away)()
    for number in range(12):
        macs._goal(others[number % 2])()
        macs.wait(4 * MINUTE, awake=tuple(others))
    assert macs.relay_disk["base"], "old entries should have been dropped"
    macs._rejoin(away)()
    macs.dial(away)
    macs.wait(40_000)
    for disk in (macs.relay_disk, *(mac.disk for mac in macs.macs.values())):
        assert not macs._sessions_on(disk, away)


def test_a_summary_that_only_the_next_greeting_confirms_lets_the_old_entries_go() -> None:
    macs = Calm()
    summing, other = sorted(macs.names, key=lambda name: macs.node(name).mac)
    macs._end_a_session(summing)()
    macs.deliver()
    macs._forget_a_day(summing)()
    macs.deliver()
    macs._tick(summing)()
    for flight in [f for f in macs.world.arrivals() if f.target == "relay"]:
        macs._arrive(flight)()
    macs._part(summing)()  # before it hears that the relay has it
    assert macs._sessions_on(macs.macs[summing].disk, summing)
    macs._rejoin(summing)()
    macs.dial(summing)
    assert not macs._sessions_on(macs.macs[summing].disk, summing)


def test_whoever_finds_that_a_summary_is_needed_writes_it_if_nobody_else_does() -> None:
    """The first in line runs an older Cortex. It sums up nothing, because it cannot
    read all there is, and it does not know that anybody waits for it."""

    macs = Calm(3)
    first, second, third = sorted(macs.names, key=lambda name: macs.node(name).mac)
    macs._end_a_session(third)()
    macs.deliver()
    macs.node(first).books._unread["a newer Mac", 1] = ["something new"]
    macs._forget_a_day(third)()
    macs.deliver()
    macs.wait(40_000)
    assert macs._sessions_on(macs.relay_disk, third), "the others wait for the first in line"
    macs.wait(40_000)
    for disk in (macs.relay_disk, macs.macs[second].disk, macs.macs[third].disk):
        assert not macs._sessions_on(disk, third)


def test_what_a_summary_covers_goes_although_something_newer_is_to_go_as_well() -> None:
    """A Mac that hears of a wish cannot tell which of its latest entries it is about."""

    macs = Calm()
    summing, other = sorted(macs.names, key=lambda name: macs.node(name).mac)
    macs._end_a_session(other)()
    macs.deliver()
    macs._forget_a_day(summing)()
    held = [flight for flight in macs.world.arrivals() if flight.target == "relay"]
    macs.world.pass_time(5)
    macs._goal(other)()  # has not heard of it yet
    for flight in held:
        macs._arrive(flight)()
    for _ in range(3):
        macs._tick(summing)()
        for flight in [f for f in macs.world.arrivals() if summing in (f.source, f.target)]:
            macs._arrive(flight)()
    macs.deliver()
    macs.wait(20_000)
    assert not macs._sessions_on(macs.macs[other].disk, other)


def test_what_an_older_cortex_cannot_read_is_there_after_its_update() -> None:
    """Suppose that marks were invented yesterday, and one Mac was not updated yet."""

    macs = Calm(short_logs=True)
    # The Mac whose name comes first sums up for all.
    older, newer = sorted(macs.names, key=lambda name: macs.node(name).mac)
    known, act = shared_json.PARTS, macs._at

    def on_an_older_cortex(name: str, work: Any) -> bool:
        parts = known - {"marks"} if name == older else known
        with patch.object(shared_json, "PARTS", parts):
            return act(name, work)

    macs._at = on_an_older_cortex  # type: ignore[method-assign]
    macs.sit_down(newer)
    assert macs.speak(newer) == ""
    marks = macs.node(newer).state.marks
    for _ in range(6):
        for name in macs.names:
            macs._goal(name)()
        macs.wait(MINUTE)
    assert macs.troubles(older) == ["needs update"] and not macs.node(older).state.marks
    # It says so with every start, also if nobody has written anything since.
    with patch.object(shared_json, "PARTS", known - {"marks"}):
        macs._die(older)()
    macs.dial(older)
    assert macs.troubles(older) == ["needs update"] * 2

    macs._at = act  # type: ignore[method-assign]
    macs._die(older)()
    macs.dial(older)
    assert macs.node(older).state.marks == marks and len(marks) == 1
    assert macs.troubles(older) == ["needs update"] * 2, "after the update there is nothing to say"
    macs.wait(20_000)
    assert "base" in macs.relay_disk, "now it can sum up again"


def test_what_was_changed_offline_after_going_back_to_a_backup_is_kept() -> None:
    macs = Calm()
    macs._restore("mac1")()  # makes the backup
    macs._goal("mac1")()
    macs._goal("mac1")()
    macs.deliver()
    macs._restore("mac1")()  # goes back to it
    macs.do("mac1", lambda node, now: node.pause("late", Pause("pause", now.wall_ms), now))
    assert macs.node("mac1").unsent == 1
    macs.dial("mac1")
    assert "late" in macs.node("mac2").state.pauses
    assert macs.node("mac1").state == macs.node("mac2").state
    assert macs.node("mac1").unsent == 0 and not macs.troubles("mac1")
    # It hears its own words from after the backup like those of any other Mac.
    own = macs.node("mac1").mac
    assert [n.by for who, n in macs.news if who == "mac1" and isinstance(n, Changed)] == [own, own]


def test_what_waited_in_a_backup_is_not_said_twice() -> None:
    """The pause was made on a train, and told and lifted after the backup."""

    macs = Calm()
    macs._part("mac1")()
    macs.do("mac1", lambda node, now: node.pause("p", Pause("pause", now.wall_ms), now))
    macs._restore("mac1")()  # makes the backup
    macs._rejoin("mac1")()
    macs.dial("mac1")
    before = macs.relay_disk[f"tip/{macs.node('mac1').mac}"]
    macs._restore("mac1")()  # goes back to it
    assert macs.node("mac1").unsent == 1
    macs.dial("mac1")
    assert macs.node("mac1").unsent == 0
    assert macs.relay_disk[f"tip/{macs.node('mac1').mac}"] == before


def test_a_relay_that_forgot_what_others_have_seen_is_named() -> None:
    """The relay and a Mac were both restored, and that Mac wrote something else."""

    macs = Calm()
    macs._restore("mac1")()  # makes the backup
    early = copy.deepcopy(macs.relay_disk)
    for name in ("mac1", "mac2"):
        macs._goal(name)()
        macs.deliver()
    macs._restore("mac1")()  # goes back to it
    macs.relay_disk = early
    macs._relay_dies()
    macs.dial("mac1")
    macs._goal("mac1")()
    macs.deliver()
    macs.dial("mac2")
    assert "relay differs" in macs.troubles("mac1") and "relay differs" in macs.troubles("mac2")


def test_a_relay_restored_from_a_copy_learns_the_token_and_waits() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    early = copy.deepcopy(macs.relay_disk)
    macs.wait(30_000)
    macs.sit_down("mac2")
    token = macs.node("mac2").floor.token
    macs._part("mac2")()  # still believes it has the floor
    macs.relay_disk = early
    macs._relay_dies()
    macs.dial("mac1")
    # mac1 never heard of the later token unless it saw it; it did.
    assert macs.relay_disk["floor"]["token"] >= token
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "elsewhere"
    macs.wait(FLOOR_MS + 15_000, awake=("mac1",))
    macs.sit_down("mac1")
    macs.wait(12_000, awake=("mac1",))
    assert macs.speak("mac1") == ""


def _set_the_clock(macs: Calm, whose: str, ahead: int) -> None:
    """The relay's is only ever wrong when its computer starts. It counts by itself then."""

    if whose == "relay":
        macs._relay_dies(ahead)
    else:
        macs.world.machines[whose].offset_ms = ahead
        macs._tick(whose)()
    _dial_again(macs)


def _dial_again(macs: Calm) -> None:
    macs.deliver()
    macs.dial(*(name for name in macs.names if macs.macs[name].line is None))


@pytest.mark.parametrize("apart", [DAY_MS, 365 * DAY_MS, -DAY_MS])
@pytest.mark.parametrize("whose", ["mac2", "relay"])
def test_while_the_clocks_disagree_requests_go_out_and_the_rest_waits(apart: int, whose: str) -> None:
    macs = Calm()
    _set_the_clock(macs, whose, apart)
    assert macs.troubles("mac2") == ["clocks disagree"]

    macs._goal("mac2")()
    macs.do("mac2", lambda node, now: node.pause("p", Pause("pause", now.wall_ms, now.wall_ms + HOUR_MS), now))
    assert macs.speak("mac1") == "paused" and macs.speak("mac2") == "paused"
    assert macs.node("mac1").state.goal is None and macs.node("mac2").unsent == 1
    macs.do("mac1", lambda node, now: node.resume(now))
    macs.sit_down("mac2")
    assert macs.speak("mac2") == "", "it has the floor and its share like any other"

    _set_the_clock(macs, whose, 0)
    assert macs.node("mac1").state.goal == macs.node("mac2").state.goal is not None
    assert macs.node("mac2").unsent == 0
    # Apart from the pause itself, nothing in anybody's books bears a wrong date.
    _, rest = macs.node("mac1").state.urgent()
    assert rest.latest_date() <= macs.now("mac1").wall_ms


@pytest.mark.parametrize("whose", ["mac1", "mac2", "relay"])
@pytest.mark.parametrize("apart", [DAY_MS, -DAY_MS])
def test_a_pause_for_half_an_hour_lasts_half_an_hour_whichever_clock_is_wrong(whose: str, apart: int) -> None:
    macs = Calm()
    _set_the_clock(macs, whose, apart)
    macs.do("mac1", lambda node, now: node.pause("p", Pause("pause", now.wall_ms, now.wall_ms + 30 * MINUTE), now))
    for _ in range(2):
        macs.wait(12 * MINUTE)
        _dial_again(macs)
        assert [macs.speak(name) for name in macs.names] == ["paused", "paused"]
    macs.wait(8 * MINUTE)
    _dial_again(macs)
    assert "paused" not in [macs.speak(name) for name in macs.names]
    # Not even a restart begins it anew.
    macs._die("mac2")()
    _dial_again(macs)
    assert macs.speak("mac2") != "paused"


@pytest.mark.parametrize("whose", ["mac1", "mac2", "relay"])
@pytest.mark.parametrize("apart", [0, 300, -300, DAY_MS, -DAY_MS])
def test_a_mac_knows_the_moment_in_which_the_next_pause_is_over(whose: str, apart: int) -> None:
    macs = Calm()
    _set_the_clock(macs, whose, apart)

    def begins(name: str, kind: str, minutes: int) -> None:
        macs.do(name, lambda node, now: node.share(
            Shared(pauses={kind: Pause(kind, now.wall_ms, now.wall_ms + minutes * MINUTE)}), now
        ))

    assert macs.node("mac1").next_end(macs.now("mac1")) is None
    begins("mac1", "pause", 30)
    macs.wait(2 * MINUTE)
    begins("mac2", "quiet", 15)
    macs.wait(3 * MINUTE)
    for node, now in ((macs.node(name), macs.now(name)) for name in macs.names):
        held = [node.pauses(now)]
        while (left := node.next_end(now)) is not None:
            just_before, now = (
                Instant(now.wall_ms + by, now.steady_ms + by) for by in (left - 1, left)
            )
            assert left > 0 and node.pauses(just_before) == held[-1]
            held.append(node.pauses(now))
        assert [set(those) for those in held] == [{"pause", "quiet"}, {"pause"}, set()]


@pytest.mark.parametrize("cortex", ["goes on", "is started again"])
@pytest.mark.parametrize("whose", ["mac1", "mac2"])
@pytest.mark.parametrize("by", [DAY_MS, HOUR_MS, -HOUR_MS, -DAY_MS])
def test_a_pause_lasts_as_long_as_it_was_meant_to_also_if_somebody_sets_a_clock(
    by: int, whose: str, cortex: str
) -> None:
    """On a train, where nobody says what time it is. The Mac tells the hour that its own clock will
    show then."""

    macs = Calm()
    macs.do("mac1", lambda node, now: node.pause("p", Pause("pause", now.wall_ms, now.wall_ms + 30 * MINUTE), now))
    macs.wait(10 * MINUTE)
    macs._part(whose)()
    macs.world.machines[whose].offset_ms = by
    if cortex == "is started again":
        macs._die(whose)()
    for left in (20, 15, 1):
        now = macs.now(whose)
        held = macs.node(whose).quiet(now)
        assert held is not None and abs(held.until - now.wall_ms - left * MINUTE) <= MINUTE // 2
        assert macs.speak(whose) == "paused"
        macs.wait(14 * MINUTE if left == 15 else 5 * MINUTE)
    assert macs.speak(whose) != "paused"


def test_a_relay_whose_clock_was_set_right_is_believed_after_a_while() -> None:
    """Nobody tells the Macs. They ask again every ten minutes."""

    macs = Calm()
    _set_the_clock(macs, "relay", 8 * HOUR_MS)
    macs._goal("mac1")()
    macs.deliver()
    assert macs.node("mac2").state.goal is None
    macs.world.machines["relay"].offset_ms = 0  # set back, which stops nothing that it counts
    macs.wait(GREET_AGAIN_MS + MINUTE)
    _dial_again(macs)
    assert macs.node("mac2").state.goal == macs.node("mac1").state.goal is not None


def test_a_minute_with_a_wrong_clock_costs_nothing() -> None:
    """Somebody tries out what happens next year, on a train."""

    macs = Calm()
    macs._part("mac2")()
    macs._goal("mac2")()
    before = macs.node("mac2").state.goal
    macs.world.machines["mac2"].offset_ms = 365 * DAY_MS
    macs.do("mac2", lambda node, now: node.pause("p", Pause("pause", now.wall_ms), now))
    macs.do("mac2", lambda node, now: node.share(Shared(marks={(node.mac, now.wall_ms): "suggestion"}), now))
    macs._die("mac2")()
    macs.world.machines["mac2"].offset_ms = 0
    macs._rejoin("mac2")()
    macs.dial("mac2")
    macs._goal("mac1")()
    macs.deliver()
    here, there = macs.node("mac1").state, macs.node("mac2").state
    assert here == there and "p" in here.standing() and not here.marks
    assert here.goal != before, "the later goal counts, although it was written after next year"
    assert not macs.troubles("mac1") and not macs.troubles("mac2")
    assert macs.node("mac2").replica.clock.last.wall_ms <= macs.now("mac2").wall_ms


def test_a_wrong_date_does_not_come_back_from_the_disk() -> None:
    """While the change waited, this Mac read enough to write down what it knows."""

    macs = Calm(short_logs=True)
    _set_the_clock(macs, "mac1", DAY_MS)
    macs.do("mac1", lambda node, now: node.set_limits({INTERRUPTIONS: 2}, now))
    for _ in range(4):
        macs._goal("mac2")()
        macs.deliver()
    assert macs.node("mac1").unsent == 1 and "snapshot" in macs.macs["mac1"].disk
    _set_the_clock(macs, "mac1", 0)
    assert macs.node("mac1").state.limits == macs.node("mac2").state.limits != {}
    macs._die("mac1")()
    _dial_again(macs)
    assert macs.node("mac1").state.limits == macs.node("mac2").state.limits
    assert macs.node("mac1").state.latest_date() <= macs.now("mac1").wall_ms


def test_a_session_forgotten_before_it_was_told_is_never_told() -> None:
    """The clock is wrong, so all of it waits, and goes from what waits."""

    macs = Calm()
    _set_the_clock(macs, "mac1", DAY_MS)
    macs._end_a_session("mac1")()
    now = macs.now("mac1").wall_ms
    forgets(macs, "mac1", now - MINUTE, now + MINUTE)
    assert not macs._sessions_on(macs.macs["mac1"].disk, "mac1")
    macs.world.pass_time(32 * DAY_MS)
    _set_the_clock(macs, "mac1", 0)
    macs.wait(20_000)
    assert not macs.node("mac2").state.sessions and macs.node("mac1").unsent == 0


def test_forgetting_everything_takes_what_another_clock_put_a_little_later() -> None:
    macs = Calm()
    macs.world.machines["mac2"].offset_ms = 4 * MINUTE
    macs._end_a_session("mac2")()
    macs.deliver()
    macs._part("mac2")()
    macs._end_a_session("mac2")()
    assert len(macs.node("mac1").state.sessions) == 1
    macs.do("mac1", lambda node, now: node.forget_everything(now))
    macs.wait(MINUTE)
    macs._rejoin("mac2")()
    _dial_again(macs)
    macs.wait(20_000)
    assert not macs.node("mac1").state.sessions and not macs.node("mac2").state.sessions
    macs.wait(5 * MINUTE)
    macs._end_a_session("mac1")()
    macs.deliver()
    assert len(macs.node("mac2").state.sessions) == 1, "what comes afterwards is kept"


@pytest.mark.parametrize("short_logs", [False, True])
@pytest.mark.parametrize("has_its_keys", [True, False])
def test_everything_can_be_forgotten_out_of_touch_and_even_without_the_keys(
    has_its_keys: bool, short_logs: bool
) -> None:
    """Somebody has locked the keychain, and wants everything gone. What stands there in plain words
    goes at once. The others hear of it when this Mac takes part again."""

    macs = Calm(short_logs=short_logs)
    for name in macs.names * 2:
        macs._name_a_goal(name)()
        macs._end_a_session(name)()
        macs.wait(MINUTE)
    mac, gone = macs.macs["mac1"], len(macs.node("mac1").state.sessions)
    assert gone == 4 and ("snapshot" in mac.disk) is short_logs
    macs._part("mac1")()
    macs._end_a_session("mac1")()  # Nobody else has heard of this one ...
    macs._end_a_session("mac2")()  # ... and this one is not known here.
    macs.world.pass_time(MINUTE)
    if has_its_keys:
        macs._forget_everything("mac1")()
    else:
        assert len(known_without_keys(mac.disk).sessions) >= (gone if short_logs else 1)
        for key, record in forget_everything_without_keys(
            mac.disk, mac.identity.mac, macs.now("mac1")
        ).items():
            mac.disk[key] = record
        mac.disk = {key: record for key, record in mac.disk.items() if record is not None}
    assert not known_without_keys(mac.disk).sessions and not known_without_keys(mac.disk).goals
    macs._die("mac1")()
    assert not macs.node("mac1").state.sessions and not macs.node("mac1").state.goals
    macs.world.pass_time(50)
    macs._goal("mac1")()
    macs._end_a_session("mac1")()
    macs._rejoin("mac1")()
    macs.dial("mac1")
    macs.wait(MINUTE)
    here, there = macs.node("mac1").state, macs.node("mac2").state
    assert here == there and not here.goals
    assert here.goal is not None and len(here.sessions) == 1, "what comes afterwards is kept"
    for disk in (macs.relay_disk, mac.disk, macs.macs["mac2"].disk):
        assert macs._sessions_on(disk, "mac1") == set(here.sessions)


def test_forgetting_everything_by_a_wrong_clock_means_the_same_on_every_mac() -> None:
    """The date of the wish is put right before anybody else hears of it."""

    macs = Calm()
    macs.sit_down("mac1")
    macs._pay("mac1")()
    macs._end_a_session("mac2")()
    macs.deliver()
    assert macs.node("mac2").state.spent
    _set_the_clock(macs, "mac1", DAY_MS)
    macs._name_a_goal("mac1")()
    macs._forget_everything("mac1")()
    assert not macs.node("mac1").state.goals and not macs._sessions_on(macs.macs["mac1"].disk, "mac1")
    macs._die("mac1")()
    _set_the_clock(macs, "mac1", 0)
    macs.wait(20_000)
    here, there = macs.node("mac1").state, macs.node("mac2").state
    assert here == there and not here.sessions and not here.goals
    macs._goal("mac1")()
    macs.deliver()
    assert macs.node("mac2").state.goal is not None, "what comes afterwards is kept"


@pytest.mark.parametrize("ahead", [0, 200, 3 * MINUTE])
def test_a_goal_set_right_after_forgetting_everything_stays(ahead: int) -> None:
    macs = Calm()
    macs.world.machines["mac2"].offset_ms = ahead
    macs._goal("mac2")()
    macs.deliver()
    macs._forget_everything("mac1")()
    macs.world.pass_time(50)
    macs._goal("mac1")()
    macs.deliver()
    assert macs.node("mac1").state.goal == macs.node("mac2").state.goal is not None


def test_a_later_goal_wins_although_the_clock_was_set_back_in_between() -> None:
    macs = Calm()
    macs.world.machines["mac2"].offset_ms = 4 * MINUTE  # as much is allowed
    macs._goal("mac2")()  # the relay has not confirmed it yet
    macs.world.machines["mac2"].offset_ms = DAY_MS
    macs._goal("mac2")()  # waits, with tomorrow's date
    later = macs.node("mac2").state.goal.value
    macs.world.machines["mac2"].offset_ms = 0
    macs.wait(MINUTE)
    _dial_again(macs)
    macs.wait(MINUTE)
    assert [macs.node(name).state.goal.value for name in macs.names] == [later, later]


def test_a_wrong_clock_throws_nothing_away() -> None:
    macs = Calm(short_logs=True)
    macs._end_a_session("mac1")()
    macs.deliver()
    macs.world.machines["mac2"].offset_ms = 365 * DAY_MS
    for _ in range(8):
        macs._goal("mac1")()
        macs.deliver()
    macs.world.machines["mac2"].offset_ms = 0
    macs.wait(20_000)
    macs.dial(*(name for name in macs.names if macs.macs[name].line is None))
    assert macs.node("mac2").state.sessions == macs.node("mac1").state.sessions != {}


def test_a_welcome_that_was_under_way_for_long_says_nothing_about_the_clock() -> None:
    macs = Calm()
    macs._hang_up("mac2")
    macs._dial("mac2")()
    for _ in range(2):  # the question, and the answer to it
        macs._arrive(macs.world.arrivals()[0])()
    macs._close_lid("mac2", warned=False)()
    macs.world.pass_time(8 * HOUR_MS)
    macs._open_lid("mac2")()
    macs.deliver()
    assert not macs.troubles("mac2") and macs.node("mac2").connection == "up"


def test_the_purse_survives_a_restart_of_the_mac() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", ""]
    macs._restart("mac1")()
    macs.dial("mac1")
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "enough"


@pytest.mark.parametrize("found_out", ["by the relay", "when it is set right", "set right at once"])
def test_a_mac_whose_clock_was_ahead_when_it_started_still_counts_what_it_used(found_out: str) -> None:
    """Its battery was empty. It thinks that it was off since yesterday."""

    macs = Calm()
    macs.sit_down("mac1")
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", ""]
    macs.world.machines["mac1"].offset_ms = DAY_MS
    macs._restart("mac1")()
    if found_out == "when it is set right":
        macs._tick("mac1")()
        macs.world.machines["mac1"].offset_ms = 0
        macs._tick("mac1")()
    elif found_out == "set right at once":  # before Cortex has written down anything
        macs.world.machines["mac1"].offset_ms = 0
    macs.dial("mac1")
    macs.sit_down("mac1")
    assert macs.speak("mac1") in ("enough", "out of touch")
    macs.world.machines["mac1"].offset_ms = 0
    macs.wait(MINUTE)
    _dial_again(macs)
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "enough"


def test_setting_the_clock_does_not_refill_the_purse_of_a_mac_out_of_touch() -> None:
    macs = Calm(alone="share")
    macs.sit_down("mac1")
    assert "enough" in [macs.speak("mac1") for _ in range(4)]
    macs._part("mac1")()
    macs.world.pass_time(2 * MINUTE)
    macs.world.machines["mac1"].offset_ms = 2 * HOUR_MS
    macs._tick("mac1")()
    macs._restart("mac1")()
    macs._sit_down("mac1")()
    assert macs.speak("mac1") == "enough"


@pytest.mark.parametrize("again", ["the process", "the Mac"])
def test_setting_the_clock_does_not_refill_the_purse(again: str) -> None:
    macs = Calm()
    macs.sit_down("mac1")
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", ""]
    macs.world.machines["mac1"].offset_ms = 2 * HOUR_MS
    if again == "the process":
        macs._die("mac1")()
    else:
        # Off, a Mac has only the clock on the wall to go by. So it writes down
        # what that says as soon as somebody has set it.
        macs._tick("mac1")()
        macs._restart("mac1")()
    macs.dial("mac1")
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "enough"


def test_a_mac_that_forgot_what_it_used_counts_all_of_it() -> None:
    """It went back to a backup, and nothing in its log would tell."""

    macs = Calm()
    macs.sit_down("mac1")
    macs._restore("mac1")()  # makes the backup

    def pay(node: Any, now: Any) -> Any:
        return node.reserve(REQUEST_CEILING, now)[1]

    for _ in range(3):
        macs.do("mac1", pay)
        macs.wait(MINUTE)
        macs.sit_down("mac1")
    macs._restore("mac1")()  # goes back to it
    macs.dial("mac1")
    macs.sit_down("mac1")
    assert not macs.node("mac1").reserve(1, macs.now("mac1"))[0]


def test_the_relay_hears_to_the_minute_when_cortex_spoke() -> None:
    """And no more about when somebody was at work than whether it was just now."""

    macs = Calm()
    macs.sit_down("mac1")
    for _ in range(2):
        assert macs.speak("mac1") == ""
        macs.wait(100_000)
    macs.node("mac1").touched(macs.now("mac1"), idle_ms=500)
    said, hear = [], macs.relay.receive

    def listen(line: str, message: Any, now: int) -> Any:
        said.append(message)
        return hear(line, message, now)

    macs.relay.receive = listen
    macs.wait(3 * MINUTE)
    ages = [age for m in said if m["op"] == "share" for _, age in m["used"]]
    idle = [m["idle_ms"] for m in said if m["op"] == "floor"]
    assert ages and all(age % MINUTE == 0 for age in ages)
    assert idle and all(each % 1_000 == 0 and each <= MINUTE for each in idle)


def test_a_fast_clock_frees_nothing_before_the_hour_is_over() -> None:
    macs = Calm()
    macs.world.machines["mac1"].drift_ppm = 5_000  # many times what a crystal is off
    macs.sit_down("mac1")
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", ""]
    macs.wait(HOUR_MS - 10_000)
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "enough"
    macs.wait(2 * MINUTE)
    macs.sit_down("mac1")
    assert macs.speak("mac1") == ""


def test_without_a_limit_everything_goes_but_is_remembered() -> None:
    macs = Calm()
    macs.deeds.most_allowed = 99
    macs.do("mac1", lambda node, now: node.set_limits({MONEY: None, INTERRUPTIONS: None}, now))
    assert macs.node("mac2").reserve(10**12, macs.now("mac2"))[0]
    macs.sit_down("mac1")
    assert {macs.speak("mac1") for _ in range(5)} == {""}
    # A limit set now counts what was said within the last hour.
    macs.do("mac1", lambda node, now: node.set_limits({INTERRUPTIONS: 6}, now))
    macs.wait(12_000)
    macs.sit_down("mac2")
    assert [macs.speak("mac2") for _ in range(2)] == ["", "enough"]



def test_logs_are_summed_up_after_some_hundreds_of_entries() -> None:
    assert CHECKPOINT_EVERY >= 100

"""Ordinary and less ordinary days of two or three linked Macs, told in full.

The simulator looks for trouble at random. These are the scenes a person would
describe, played by the same nodes and the same relay in a calm world.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from countermand.lab import Tape, Weather

from cortex.link.books import CHECKPOINT_EVERY
from cortex.link.node import READING_MS
from cortex.link.outcome import Left, Trouble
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
from cortex.tests.simulation.macs import LIMITS, REQUEST_CEILING, LinkStory

MINUTE = 60_000


class Calm(LinkStory):
    """The same story without luck: the test decides what happens."""

    def __init__(self, macs: int = 2, *, alone: str = "quiet", short_logs: bool = False) -> None:
        self.news: list[tuple[str, Any]] = []
        super().__init__(Tape(replay=[]), Weather(), macs=macs)
        self.world.calm = True
        self.alone = dict.fromkeys(self.names, alone)
        self.short_logs = short_logs
        for name in self.names:
            self._hang_up(name)
            self._wake(name)
        self.relay = self._wake_relay(unwatched=False)
        self.dial(*self.names)

    def _hear(self, name: str, news: object) -> None:
        self.news.append((name, news))

    def node(self, name: str) -> Any:
        return self.macs[name].node

    def now(self, name: str) -> Any:
        return self._instant(name)

    def do(self, name: str, act: Any) -> None:
        self._at(name, act)
        self.deliver()

    def deliver(self) -> None:
        delivered = 0
        while arrivals := self.world.arrivals():
            self._arrive(arrivals[0])()
            delivered += 1
            assert delivered < 5_000, "they talk without end"
        self.check()

    def dial(self, *names: str) -> None:
        for name in names:
            self._dial(name)()
        self.deliver()

    def sit_down(self, name: str) -> None:
        self._sit_down(name)()
        self.deliver()

    def speak(self, name: str) -> str:
        """Try to interrupt. Returns why not, or nothing if it was allowed."""

        verdicts = []

        def act(node: Any, now: Any) -> Any:
            verdict, outcome = node.speak("suggestion", now)
            verdicts.append(verdict)
            return outcome

        self.do(name, act)
        if verdicts[0].may:
            self.deeds.spoke.append((self.world.now, name))
        return str(verdicts[0].why)

    def wait(self, milliseconds: int, *, awake: tuple[str, ...] | None = None) -> None:
        """Let time pass in small steps, with everybody's ticker running."""

        names = self.names if awake is None else awake
        while milliseconds > 0:
            step = min(milliseconds, 20_000)
            self.world.pass_time(step)
            milliseconds -= step
            for name in names:
                self._tick(name)()
            self.deliver()

    def troubles(self, name: str) -> list[str]:
        return [n.what for who, n in self.news if who == name and isinstance(n, Trouble)]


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
    macs.wait(HOUR_MS, awake=("mac2",))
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


def test_a_pause_reaches_every_mac_and_so_does_its_end() -> None:
    macs = Calm(3)
    macs.sit_down("mac1")
    macs.do("mac1", lambda node, now: node.pause("p", Pause("pause", now.wall_ms, by="a"), now))
    assert [macs.speak(name) for name in macs.names] == ["paused"] * 3
    macs.do("mac3", lambda node, now: node.resume(now))
    macs.sit_down("mac1")
    assert macs.speak("mac1") == ""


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


def test_only_the_mac_in_use_may_say_where_the_person_left_off() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    macs.do("mac2", lambda node, now: node.left_off({"goal": "old"}, now))
    assert "head" not in macs.relay_disk
    # A Mac that slept through the end of its grant still believes it. The
    # relay does not.
    stale = {"op": "head", "mac": macs.node("mac2").mac, "token": 0, "epoch": 1, "box": "aa"}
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
    lost.share(Shared(forgotten={"s": 1}), macs.now("mac2"))
    entry = lost.books._log[lost.mac, 1].to_json()
    letter = {"op": "entries", "entries": [entry], "more": False}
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


def test_what_was_written_offline_after_going_back_to_a_backup_is_kept() -> None:
    macs = Calm()
    macs._restore("mac1")()  # makes the backup
    macs._goal("mac1")()
    macs._goal("mac1")()
    macs.deliver()
    macs._restore("mac1")()  # goes back to it
    macs.do("mac1", lambda node, now: node.pause("late", Pause("pause", now.wall_ms), now))
    macs.dial("mac1")
    macs.wait(20_000)
    assert "late" in macs.node("mac2").state.pauses
    assert macs.node("mac1").state == macs.node("mac2").state
    assert macs.node("mac1").unsent == 0 and not macs.troubles("mac1")


def test_a_restored_mac_may_learn_from_another_log_that_its_own_has_split() -> None:
    macs = Calm()
    macs._restore("mac1")()  # makes the backup
    for name in ("mac2", "mac2", "mac2", "mac1", "mac2", "mac1"):
        macs._goal(name)()
        macs.deliver()
    macs._restore("mac1")()  # goes back to it
    macs._goal("mac1")()
    macs.dial("mac1")
    macs.wait(20_000)
    assert macs.node("mac1").unsent == 0 and not macs.troubles("mac1")
    assert macs.node("mac1").state == macs.node("mac2").state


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


def test_a_mac_whose_clock_is_far_ahead_is_named_not_believed() -> None:
    macs = Calm()
    macs.world.machines["mac2"].offset_ms = DAY_MS
    macs._goal("mac2")()
    macs.deliver()
    assert "clock is wrong" in macs.troubles("mac1")
    assert macs.node("mac1").state.goal is None
    assert macs.node("mac1").replica.clock.last.wall_ms < 1_900_000_000_000 + HOUR_MS


def test_the_purse_survives_a_restart_of_the_mac() -> None:
    macs = Calm()
    macs.sit_down("mac1")
    assert [macs.speak("mac1") for _ in range(3)] == ["", "", ""]
    macs._restart("mac1")()
    macs.dial("mac1")
    macs.sit_down("mac1")
    assert macs.speak("mac1") == "enough"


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

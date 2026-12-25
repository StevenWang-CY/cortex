"""What was said, what the journal says became of it, and what is not said because of that."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.services.eval.helpfulness import (
    BREAK,
    DAY_MS,
    Became,
    Helpfulness,
    How,
    Outcome,
    what_became_of,
)
from cortex.services.presentation.request import Fate
from cortex.services.presentation.spoken import Spoken
from cortex.tests.support.shelf import Shelf
from cortex.tests.unit.transaction_desk import MINUTE_MS, Desk

# -- what the journal says --------------------------------------------------

Story = Callable[[Desk], Awaitable[Any]]


async def _nobody_decides(desk: Desk) -> None:
    return None


async def _pressed(desk: Desk) -> None:
    await desk.agree()


async def _done(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made")


async def _kept(desk: Desk) -> None:
    await _done(desk)
    desk.wait(5 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _undone(desk: Desk) -> None:
    await _done(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="undone")


async def _undo_not_answered(desk: Desk) -> None:
    await _done(desk)
    await desk.undo()


async def _switched_off_afterwards(desk: Desk) -> None:
    """Whoever switches this kind of change off wants what it has done back."""

    await _done(desk)
    await desk.ladder.withdraw()
    await desk.coordinator.close_what_is_over()


async def _undo_that_failed(desk: Desk) -> None:
    await _done(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck")


async def _failed(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="failed")


async def _failed_and_left(desk: Desk) -> None:
    await _failed(desk)
    desk.wait(6 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _not_answered(desk: Desk) -> None:
    await desk.agree()
    desk.wait(5 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _turned_down(desk: Desk) -> None:
    await desk.coordinator.abandon("int_1", "turned_down")


async def _run_out(desk: Desk) -> None:
    desk.wait(6 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _paused(desk: Desk) -> None:
    await desk.coordinator.abandon("int_1", "paused")


async def _restarted(desk: Desk) -> None:
    await desk.restart()


@pytest.mark.parametrize(
    ("story", "outcome"),
    [
        (_nobody_decides, None),
        (_pressed, None),
        (_done, None),
        (_kept, "kept"),
        (_undone, "undone"),
        (_undo_not_answered, "undone"),
        (_switched_off_afterwards, "undone"),
        (_undo_that_failed, "undone"),
        (_failed, "failed"),
        (_failed_and_left, "failed"),
        (_not_answered, "failed"),
        (_turned_down, "turned_down"),
        (_run_out, "run_out"),
        (_paused, None),
        (_restarted, None),
    ],
)
async def test_the_journal_says_what_became_of_it(story: Story, outcome: Outcome | None) -> None:
    desk = await Desk.open()
    await story(desk)
    assert what_became_of(await desk.transaction()) == outcome


# -- what was said ----------------------------------------------------------


class Said:
    """What Cortex says over some weeks, and what somebody makes of it."""

    def __init__(self) -> None:
        self.clock = FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=10**15)
        self.shelf = Shelf()
        self.names = 0
        self.key = "one"
        """That of the digests. Whoever wants everything forgotten has another one."""
        self.knows = self.begins()

    def begins(self) -> Helpfulness:
        return Helpfulness(self.shelf, self.clock, lambda name: f"{self.key} {len(name)} {name[:1]}")

    async def starts_again(self) -> None:
        self.knows = self.begins()
        await self.knows.load()

    def passes(self, *, hours: float = 0, days: float = 0) -> None:
        passed = round((hours + 24 * days) * 3_600_000)
        self.clock.advance(wall_ms=passed, monotonic_ns=passed * 1_000_000)

    async def says(
        self, reason: str, became: Became | None, *, about: str = "", seen: bool = True
    ) -> None:
        self.names += 1
        await self.knows.shown(f"int_{self.names}", reason, about=about)
        await self.knows.ended(f"int_{self.names}", became, seen=seen)

    def silent_for(self, reason: str) -> float | None:
        """Days."""

        until = {one.reason: one.until for one in self.knows.spoken().silent}.get(reason)
        return None if until is None else (until - self.clock.unix_ms()) / DAY_MS


@pytest.fixture
def said() -> Said:
    return Said()


async def test_nothing_is_said_twice_about_the_same_thing_for_four_hours(said: Said) -> None:
    await said.says("same error", "turned_down", about="parser.rs")
    assert not said.knows.may_say("same error", "parser.rs")
    assert said.knows.may_say("same error", "lexer.rs")
    assert said.knows.may_say("adrift", "parser.rs")
    said.passes(hours=3.9)
    await said.starts_again()
    assert not said.knows.may_say("same error", "parser.rs")
    said.passes(hours=0.1)
    assert said.knows.may_say("same error", "parser.rs")


async def test_a_name_of_somebodys_is_not_written_down(said: Said) -> None:
    await said.says("same error", "kept", about="src/parser.rs\nrustc E0382")
    assert "parser" not in str(said.shelf.written)
    assert "E0382" not in str(said.shelf.written)


async def test_without_the_key_nobody_can_try_which_name_it_was(said: Said) -> None:
    await said.says("same error", "kept", about="parser.rs")
    [kept] = json.loads(said.shelf.written["what_was_said"])["said"]
    assert kept["about"] == "one 9 p"
    said.key = "another"
    await said.starts_again()
    assert said.knows.may_say("same error", "parser.rs"), "nobody knows any more that it was this"


async def test_what_a_study_leaves_unsaid_is_as_far_away_as_what_was_said(said: Said) -> None:
    await said.knows.left_unsaid("adrift", "write the report")
    assert not said.knows.may_say("adrift", "write the report")
    assert (said.knows.spoken(), dict(said.knows.open)) == (Spoken(), {})


async def test_two_in_a_row_are_free_and_then_each_silence_is_twice_as_long(said: Said) -> None:
    for became in ("turned_down", "run_out"):
        await said.says("adrift", became)
        assert said.knows.may_say("adrift")
    for days in (2, 4, 8, 16, 32, 32):
        await said.says("adrift", "run_out")
        assert said.silent_for("adrift") == days
        assert not said.knows.may_say("adrift")
        assert said.knows.may_say("same error"), "each reason stands for itself"
        await said.starts_again()
        said.passes(days=days - 0.01)
        assert not said.knows.may_say("adrift")
        said.passes(days=0.01)
        assert said.knows.may_say("adrift")


@pytest.mark.parametrize("became", ["kept", "undone", "failed", "taken_up"])
async def test_one_press_and_it_begins_anew(said: Said, became: Became) -> None:
    for _ in range(2):
        await said.says(BREAK, "turned_down")
    await said.says(BREAK, became)
    for _ in range(2):
        await said.says(BREAK, "turned_down")
        assert said.knows.may_say(BREAK)
    await said.says(BREAK, "turned_down")
    assert said.silent_for(BREAK) == 2


async def test_nobody_has_let_pass_what_they_never_saw(said: Said) -> None:
    for _ in range(5):
        await said.says("scattered", "run_out", seen=False)
        await said.says("scattered", None)
    assert said.knows.may_say("scattered")


async def test_whoever_wants_to_hear_of_it_again_does(said: Said) -> None:
    for _ in range(4):
        await said.says("adrift", "turned_down")
    assert said.silent_for("adrift") == 4
    await said.knows.speak_again("adrift")
    assert said.knows.may_say("adrift")
    await said.starts_again()
    await said.says("adrift", "turned_down")
    assert said.knows.may_say("adrift"), "it begins anew"


async def test_a_clock_that_is_set_back_makes_no_silence_longer(said: Said) -> None:
    for _ in range(3):
        await said.says("adrift", "turned_down", about="write the report")
    said.clock.jump_wall(-30 * DAY_MS)
    assert said.knows.may_say("adrift", "write the report")


async def test_the_sum_of_four_weeks(said: Said) -> None:
    await said.says("adrift", "kept")
    said.passes(days=28)
    for became in ("kept", "undone", "failed", "turned_down", "run_out", None):
        await said.says("same error", became)
    for became in ("taken_up", "run_out"):
        await said.says(BREAK, became)
    await said.says("", "kept")
    assert (said.knows.spoken().times, said.knows.spoken().taken) == (8, 4), "breaks are among them"
    await said.starts_again()
    assert (said.knows.spoken().times, said.knows.spoken().taken) == (8, 4)


async def test_a_break_that_was_taken_without_a_press_was_taken_up(said: Said) -> None:
    for _ in range(3):
        await said.says(BREAK, "run_out")
    assert said.silent_for(BREAK) == 2
    await said.knows.taken_up(BREAK)
    assert said.knows.may_say(BREAK)
    assert (said.knows.spoken().times, said.knows.spoken().taken) == (3, 1)


async def test_whoever_has_asked_for_breaks_lets_none_pass_and_they_count(said: Said) -> None:
    for number in range(5):
        await said.knows.shown(f"break_{number}", BREAK, asked_for=True)
        await said.knows.ended(f"break_{number}", "turned_down")
    assert said.knows.may_say(BREAK)
    assert said.knows.spoken().times == 5


async def test_an_end_counts_once_however_often_it_is_said(said: Said) -> None:
    await said.knows.shown("a", "adrift")
    for _ in range(5):
        await said.knows.ended("a", "turned_down")
        await said.knows.ended("nobody knows it", "turned_down")
    assert said.knows.may_say("adrift")


async def test_what_is_open_outlives_the_process_and_any_month(said: Said) -> None:
    await said.says("adrift", "kept")
    await said.knows.shown("b", "same error")
    await said.knows.shown("c", "")
    said.passes(days=60)
    await said.says("adrift", "kept")
    await said.starts_again()
    assert dict(said.knows.open) == {"b": "same error", "c": ""}
    await said.knows.ended("b", "undone")
    await said.knows.ended("c", "kept")
    assert dict(said.knows.open) == {}


async def test_how_it_was_is_written_beside_it_until_somebody_wants_that_forgotten(
    said: Said,
) -> None:
    how = How(waited=360, moment="a step was over", deep=True, hard=True)
    await said.knows.shown("a", "adrift", how=how)
    [kept] = json.loads(said.shelf.written["what_was_said"])["said"]
    assert kept["how"] == {
        "waited": 360, "moment": "a step was over", "deep": True, "hard": True,
    }  # fmt: skip
    for _ in range(3):
        await said.says("adrift", "turned_down")
    await said.knows.begin_anew()
    assert said.knows.may_say("adrift")
    kept = json.loads(said.shelf.written["what_was_said"])["said"][0]
    assert (kept["how"]["deep"], kept["how"]["hard"]) == (False, False)


async def test_of_a_request_to_claude_is_known_what_became_of_its_suggestion(said: Said) -> None:
    await said.knows.shown("a", "same error", asked="ask_1", by_claude=True)
    await said.knows.shown("b", "same error", asked="ask_2")
    await said.knows.shown("c", "same error")
    await said.starts_again()
    assert said.knows.fate("ask_1") == Fate(True, None, open=True)
    await said.knows.agreed("a")
    assert said.knows.fate("ask_1") == Fate(True, "kept", open=True)
    await said.knows.ended("a", "undone")
    await said.knows.agreed("a")
    assert said.knows.fate("ask_1") == Fate(True, "undone"), "it was over by then"
    await said.knows.ended("b", "run_out")
    assert said.knows.fate("ask_2") == Fate(False, "run_out")
    # Somebody has asked from the card, and the answer has taken the place of what stood there.
    await said.knows.written_by_claude("c", "ask_3")
    await said.starts_again()
    assert said.knows.fate("ask_3") == Fate(True, None, open=True)
    assert said.knows.fate("ask_4") is None and said.knows.fate("") is None


async def test_what_was_said_long_ago_goes_on_the_daily_round_and_not_before(said: Said) -> None:
    """The clock may be months ahead for an hour. Then nobody comes round."""

    def written() -> list[str]:
        return [one["name"] for one in json.loads(said.shelf.written["what_was_said"])["said"]]

    await said.says("adrift", "kept")
    await said.knows.shown("open", "same error")
    said.passes(days=28)
    await said.says("adrift", "kept")
    assert written() == ["int_1", "open", "int_2"]
    await said.knows.tidy()
    assert written() == ["open", "int_2"]


async def test_once_everything_is_erased_nothing_is_known_of_it(said: Said) -> None:
    for _ in range(3):
        await said.says("adrift", "turned_down", about="write the report")
    async with said.knows.forget():
        said.shelf.written.clear()
        saying = asyncio.create_task(said.says("same error", "kept"))
        await asyncio.sleep(0.01)
        assert said.shelf.written == {}, "whoever writes something waits until it is over"
    await saying
    assert "adrift" not in str(said.shelf.written)
    assert said.knows.may_say("adrift", "write the report")
    assert (said.knows.spoken(), dict(said.knows.open)) == (Spoken(), {})


async def test_of_a_day_that_was_erased_nothing_is_known_of_it(said: Said) -> None:
    """Neither what was said on it, nor a silence that has begun then."""

    await said.says("same error", "kept", about="before")
    said.passes(days=1)
    first = said.clock.unix_ms()
    for _ in range(3):
        await said.says("adrift", "turned_down", about="private")
    assert not said.knows.may_say("adrift", "private")
    said.passes(days=1)
    until = said.clock.unix_ms()
    await said.says("same error", "kept", about="after")
    await said.knows.forget_between(first, until)
    for _ in range(2):
        assert [one.reason for one in said.knows._spoken] == ["same error", "same error"]
        assert said.knows.may_say("adrift", "private")
        await said.starts_again()
    kept = json.loads(said.shelf.written["what_was_said"])
    assert "adrift" not in str(kept) and len(kept["said"]) == 2

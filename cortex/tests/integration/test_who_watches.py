"""Somebody who watches a lecture or a film, and touches nothing for a long time.

A program that plays keeps the display awake. So whoever has it in front of them is there, for half
an hour without a touch, and the camera stays closed. A tool that keeps the whole Mac awake plays
nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cortex.services.presentation.words import MINUTE_MS
from cortex.tests.integration.test_a_week import MONDAY
from cortex.tests.support.played import CHROME, CODE
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Tab, until
from cortex.tests.support.somebody import HERE, RAIN, Somebody

LECTURE = Tab(4, "Lecture 7: LR parsing", "https://www.youtube.com/watch?v=7", "video")


def line(her: Somebody) -> list[str]:
    return [f"{HERE.clock(stroke.start)} to {HERE.clock(stroke.end)}" for stroke in her.day.table.strokes]


async def begins(her: Somebody, goal: str = "Understand LR parsing") -> None:
    her.browser.tabs.append(LECTURE)
    await her.begins()
    her.window.say("GOAL_SET", title=goal)


def test_a_lecture_about_the_goal_counts_to_it(tmp_path: Path) -> None:
    """Fifty-two minutes with a touch every few minutes, and twenty-five without any."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        her.goes_to(CHROME, LECTURE)
        her.mac.plays = True
        await her.watches(52)
        await her.sits_still(25)
        her.mac.is_typed_on()
        await her.sits_still(1)
        [stroke] = her.day.table.strokes
        assert stroke.end - stroke.start >= 76 * MINUTE_MS
        assert her.day.detail == "One hour fifteen on it, since 9:00."
        [piece] = [part.said for part in her.day.table.parts if part.told]
        assert piece.startswith("9:00 to 10:1") and piece.endswith(", with one thing.")
        assert her.eyes.uses == [], "and no light was needed for that"
        await her.ends()

    in_played_time(story, within=60)


@pytest.mark.parametrize("estimate", [True, False])
def test_a_film_that_somebody_has_left_running_ends_after_half_an_hour(
    tmp_path: Path, estimate: bool
) -> None:
    """Also if nobody looks but the day itself, which does so every half minute."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        if not estimate:
            change = {"keyboard_and_mouse": False, "suggestions": False}
            her.window.say("SETTINGS_SYNC", change=change)
            await until(lambda: not her.parts.settings.now.suggestions)
        her.goes_to(CHROME, RAIN)
        her.mac.plays = True
        await her.reads(10)
        await her.sits_still(150)
        [stroke] = her.day.table.strokes
        assert 35 * MINUTE_MS <= stroke.end - stroke.start <= 40 * MINUTE_MS, line(her)
        await her.ends()

    in_played_time(story, within=60)


def test_a_mac_that_is_kept_awake_plays_nothing(tmp_path: Path) -> None:
    """Their lunch would be on the line."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        her.mac.kept_awake = True
        her.goes_to(CHROME, RAIN)
        await her.reads(10)
        await her.sits_still(20)
        await her.reads(10)
        first, second = her.day.table.strokes
        assert first.end - first.start <= 10 * MINUTE_MS, line(her)
        assert second.start - first.end >= 19 * MINUTE_MS
        await her.ends()

    in_played_time(story, within=60)


@pytest.mark.parametrize("covered", [False, True], ids=["in a window", "over the whole display"])
def test_twenty_minutes_of_videos_need_no_touch(tmp_path: Path, covered: bool) -> None:
    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her, "Write the parser")
        her.goes_to(CODE)
        await her.writes(20)
        her.goes_to(CHROME, RAIN)
        her.mac.plays, her.mac.covered = True, covered
        await her.sits_still(28)
        said = [(card.at, card.title) for card in her.said]
        if covered:
            assert said == [], "nobody speaks over a film"
        else:
            assert said == [("9:40", "Twenty minutes on youtube.com.")]
        assert her.day.detail in ("Nineteen minutes on it, since 9:00.", "Twenty minutes on it, since 9:00.")
        await her.ends()

    in_played_time(story, within=60)


@pytest.mark.parametrize("shown", [RAIN, LECTURE], ids=["a film", "a lecture about the goal"])
def test_a_film_is_a_break_and_a_lecture_about_the_goal_is_work(tmp_path: Path, shown: Tab) -> None:
    """The line goes on for both of them."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        her.goes_to(CODE)
        await her.writes(62)
        her.goes_to(CHROME, shown)
        her.mac.plays = True
        await her.sits_still(28)
        her.mac.plays = False
        her.goes_to(CODE)
        await her.writes(20)
        assert len(her.day.table.strokes) == 1, line(her)
        breaks = [card.title for card in her.said if "break" in card.title]
        if shown is RAIN:
            assert breaks == [] and her.parts.breaks.lately().worked <= 20 * MINUTE_MS
        else:
            assert breaks == ["One hour thirty without a break."]
        await her.ends()

    in_played_time(story, within=60)


def test_a_film_in_the_afternoon_is_somewhere_else_as_well(tmp_path: Path) -> None:
    """A lunch before it is no reason to say nothing."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her, "Write the parser")
        her.goes_to(CODE)
        await her.writes(30)
        await her.is_away(45)
        await her.writes(20)
        her.goes_to(CHROME, RAIN)
        her.mac.plays = True
        await her.sits_still(25)
        assert [(card.at, card.title) for card in her.said] == [
            ("10:55", "Twenty minutes on youtube.com.")
        ]
        await her.ends()

    in_played_time(story, within=60)


def test_a_pause_and_a_lid_during_a_film(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        her.goes_to(CHROME, RAIN)
        her.mac.plays = True
        await her.reads(10)
        her.window.say("PAUSE_ACT", kind="pause")
        await until(lambda: her.parts.quiet.paused)
        asked = her.mac.asked["front_plays"]
        await her.sits_still(20)
        assert her.mac.asked["front_plays"] == asked, "in a pause nobody asks"
        [before] = her.day.table.strokes
        assert before.end - before.start <= 10 * MINUTE_MS, line(her)
        her.window.say("PAUSE_ACT", kind="resume")
        await until(lambda: not her.parts.quiet.paused)
        her.mac.is_typed_on()
        await her.sits_still(6)
        her.mac.locked = True
        time.clock.sleep(3_600_000)
        her.mac.locked = False
        await her.sits_still(10)
        assert len(her.day.table.strokes) == 2, line(her)
        assert her.day.table.strokes[1].end - her.day.table.strokes[1].start <= 6 * MINUTE_MS, (
            "nobody has touched it since the lid was open, and that is more than an hour ago"
        )
        await her.ends()

    in_played_time(story, within=60)


def test_a_call_is_over_after_two_hours_also_if_it_keeps_the_display_awake(tmp_path: Path) -> None:
    """As every program for calls does. It has a limit of its own, and the two do not add up."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        her.mac.plays = True
        await her.is_on_a_call(150, listens=True)
        [stroke] = her.day.table.strokes
        assert 119 * MINUTE_MS <= stroke.end - stroke.start <= 121 * MINUTE_MS, line(her)
        await her.ends()

    in_played_time(story, within=60)


def test_whoever_breathes_along_is_on_a_break(tmp_path: Path) -> None:
    """The breathing screen keeps the display awake as well, and is in front."""

    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await begins(her)
        her.goes_to(CODE)
        await her.writes(20)
        her.mac.front, her.mac.plays = "com.cortex.daemon", True
        await her.sits_still(10)
        her.mac.plays = False
        her.goes_to(CODE)
        await her.writes(10)
        assert len(her.day.table.strokes) == 2, line(her)
        await her.ends()

    in_played_time(story, within=60)

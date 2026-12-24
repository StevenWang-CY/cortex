"""Days of somebody who writes a parser: what Cortex says to her, when, with which words, and what
it leaves unsaid."""

from __future__ import annotations

import asyncio
import random
import shutil
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.views import FocusView
from cortex.services.keeping.today import Measured
from cortex.services.presentation.facts import Stay
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME, CODE
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.support.programs import Browser, Editor, Open, until
from cortex.tests.support.somebody import (
    DOCS,
    HERE,
    MINUTE,
    PAPER,
    RAIN,
    SHOP,
    ZOOM,
    Said,
    Somebody,
)

MONDAY = datetime(2026, 12, 14, 9, tzinfo=UTC)


def minutes(at: str) -> int:
    hour, minute = at.split(":")
    return 60 * int(hour) + int(minute)


def is_between(first: str, card: Said, last: str) -> bool:
    return minutes(first) <= minutes(card.at) <= minutes(last)


async def monday(her: Somebody) -> None:
    """An error, an hour of writing, a call, lunch, a paper, a film, and an hour more."""

    her.window.say("GOAL_SET", title="Write the parser")
    her.opens("src/parser.py", 40)
    await her.writes(20)
    her.runs_into("Expected 1 positional argument", 44)
    await her.writes(28)
    her.editor.file.diagnostics.clear()
    await her.writes(62)
    await her.is_on_a_call(20)
    her.goes_to(CODE)
    await her.writes(6)
    await her.is_away(45)
    her.goes_to(CHROME, PAPER)
    await her.reads(25)
    her.presses = lambda card: "do" if "youtube" in card.title else None
    her.goes_to(CHROME, RAIN)
    await her.watches(22)
    her.opens("src/parser.py", 131)
    await her.writes(65)


@pytest.mark.parametrize("estimate", [True, False], ids=["with the estimate", "without it"])
def test_a_day_and_the_morning_after_it(tmp_path: Path, estimate: bool) -> None:
    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await her.begins()
        her.window.say("SETTINGS_SYNC", change={"keyboard_and_mouse": estimate})
        await monday(her)

        error, a_break, film = her.said
        assert (error.text, error.label) == ("parser.py, line 44: Expected 1 positional argument.", "Open it")
        assert (a_break.text, a_break.why) == ("Ten minutes, best away from the desk.", ())
        assert (film.text, film.label) == ("On now: Write the parser.", "Go there")
        assert film.title in ("Twenty minutes on youtube.com.", "Twenty-one minutes on youtube.com.")
        [why] = film.why
        assert why.startswith("You were last at work on that page at 12:2")
        assert her.browser.front == PAPER, "one press, and she was back at it"
        # With one thing in front she may be writing past it, and is offered a break later: here as
        # soon as her call is over.
        first, last = ("9:40", "9:45") if estimate else ("9:28", "9:33")
        assert is_between(first, error, last) and error.title.startswith("The same error for ")
        first, last = ("11:10", "11:11") if estimate else ("10:30", "10:35")
        assert is_between(first, a_break, last) and a_break.title.endswith(" without a break.")

        her.window.say("PAUSE_ACT", kind="day")
        await until(lambda: her.day.begin is not None)
        assert (her.day.title, her.day.begin and her.day.begin.title) == (
            "Done for today.", "parser.py, line 131"
        )  # fmt: skip
        told = " ".join(her.day.told)
        assert ("The longest piece was one hour" in told, "The same error, from " in told) == (estimate, estimate)
        assert any(stroke.weight for stroke in her.day.table.strokes) is estimate
        assert bool(her.day.table.underlined) is estimate
        assert her.day.begin is not None
        her.window.say("PICK_UP_ACT", ids=[her.day.begin.id], tomorrow=True, request_id="1")
        await until(lambda: her.day.begin is not None and her.day.begin.note == "Tomorrow begins here")

        await her.is_away(5)
        time.clock.sleep(18 * HOUR_MS)
        her.opens("README.md", 20)
        await her.writes(3)
        [row] = her.day.pick_up
        assert (row.title, row.detail) == ("parser.py, line 131", "where you wanted to begin")
        her.window.say("PICK_UP_ACT", ids=[row.id], request_id="2")
        await until(lambda: her.editor.file.path == "src/parser.py")
        await her.writes(2)
        assert her.day.pick_up == ()
        her.window.say("GOAL_SET", title="write the  parser")
        # Without the estimate nobody can tell the film from the rest.
        long = "three hours forty" if estimate else "four hours"
        await until(lambda: her.day.detail.startswith(f"Last on it yesterday, for {long}"))
        assert her.day.pick_up == (), "she is there already"
        assert len(her.said) == 3

        her.window.say("PAGE_WATCH", page="focus", on=True)
        page = FocusView.model_validate(await her.window.hears("FOCUS_VIEW"))
        assert page.title == ("With one thing since 7:58." if estimate else "Switched off.")
        await her.ends()

    in_played_time(story, within=100)


def test_a_film_in_the_evening_is_no_work_on_the_goal(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY.replace(hour=19))
        await her.begins()
        her.window.say("GOAL_SET", title="Write the parser")
        her.opens("src/parser.py", 40)
        await her.writes(40)
        her.goes_to(CHROME, RAIN)
        her.mac.plays = True
        await her.watches(110)
        assert her.day.title == "Write the parser"
        assert her.day.detail in (
            "Thirty-nine minutes on it, since 19:00.", "Forty minutes on it, since 19:00.",
        )  # fmt: skip
        [evening] = her.day.table.strokes
        long = evening.end - evening.start
        assert long > 145 * MINUTE_MS, "nobody has left"
        weight = {long * n // (len(evening.weight) - 1): one for n, one in enumerate(evening.weight)}
        assert any(one for at, one in weight.items() if at < 40 * MINUTE_MS)
        assert not any(one for at, one in weight.items() if at > 55 * MINUTE_MS), "a film weighs nothing"
        [piece] = [part.said for part in her.day.table.parts if part.told]
        assert piece.startswith("19:00 to 19:") and piece.endswith(", in one piece.")
        assert not any("without a break" in card.title for card in her.said)

        her.window.say("PAUSE_ACT", kind="day")
        await until(lambda: her.day.begin is not None)
        assert her.day.begin is not None and her.day.begin.title == "parser.py, line 40"
        await her.ends()

    in_played_time(story, within=60)


def test_whoever_listens_on_calls_all_morning_is_at_their_mac_and_offered_a_break(
    tmp_path: Path,
) -> None:
    async def story(time: PlayedTime) -> None:
        her = Somebody(tmp_path, time, MONDAY)
        await her.begins()
        await her.writes(12)
        await her.is_on_a_call(50, listens=True)
        her.goes_to(CODE)
        await her.writes(4)
        await her.is_on_a_call(40, listens=True)
        assert her.said == [], "nobody interrupts a call"
        her.goes_to(CODE)
        await her.writes(3)
        [stroke] = her.day.table.strokes
        assert stroke.end - stroke.start > 107 * MINUTE_MS
        [a_break] = her.said
        assert a_break.title == "One hour forty-five without a break."
        await her.ends()

    in_played_time(story, within=60)


@pytest.mark.to_the_moment
def test_a_night_that_goes_on_past_four_is_one(tmp_path: Path) -> None:
    async def story(time: PlayedTime) -> None:
        him = Somebody(tmp_path, time, MONDAY.replace(day=15, hour=1, minute=30))
        await him.begins()
        him.window.say("GOAL_SET", title="Migrate the database")
        him.opens("src/migrate.py", 40)
        await him.writes(158)
        assert (him.day.title, him.day.day) == ("Migrate the database", "2026-12-14")
        assert him.day.detail == "Two hours thirty-five on it, since 1:30."
        [a_break] = him.said
        assert a_break.title.endswith("without a break.")

        him.window.say("PAUSE_ACT", kind="day")
        await until(lambda: him.day.begin is not None)
        assert him.day.detail.startswith("Two hours thirty-five, from 1:30 to 4:0")
        await him.is_away(16 * 60 + 50)
        assert him.day.title == "Done for today."
        await him.writes(12)
        assert (him.day.day, him.day.quieted) == ("2026-12-15", None), "he has slept"
        assert him.day.title == "Working since 20:58."
        await him.ends()

    in_played_time(story, within=60)


# -- killed at any moment ------------------------------------------------------


class Left(NamedTuple):
    """What was on the disk when Cortex was killed, and what was in front then."""

    folder: Path
    at: int
    front: str
    file: Open
    page: str
    piece: int | None
    """Since when they had been with one thing, if that was for ten minutes."""


def test_whoever_is_killed_at_any_moment_of_the_day_repeats_nothing(tmp_path: Path) -> None:
    """What was said is known, a break is offered once, and a piece of time goes on."""

    async def day(time: PlayedTime) -> list[Left]:
        her, left = Somebody(tmp_path / "storage", time, MONDAY), []
        await her.begins()
        playing = asyncio.create_task(monday(her))
        dice = random.Random(4)
        while not playing.done():
            await time.passes(dice.uniform(2, 22) * MINUTE)
            there = tmp_path / f"killed {len(left)}"
            # In the thread that writes, so nothing is half written.
            await her.daemon.home.database.read(
                lambda _, there=there: shutil.copytree(tmp_path / "storage", there)
            )
            assert her.browser.front is not None
            file = her.editor.file
            piece = her.parts.following.piece if her.mac.front != ZOOM else None
            left.append(Left(
                there, time.clock.unix_ms(), her.mac.front,
                Open(file.path, file.first, file.last, list(file.diagnostics)), her.browser.front.title,
                piece.start_ms if piece is not None and piece.seconds > 10 * MINUTE else None,
            ))  # fmt: skip
        await playing
        await her.ends()
        return left

    async def goes_on(killed: Left) -> None:
        mac = Mac(killed.folder, clock=FakeClock(wall_unix_ms=killed.at + 5_000, mono_ns=10**12), calendar=HERE)
        editor = Editor(mac.clock, killed.file.path, repository=SHOP, folder="/work/shop")
        browser = Browser(mac.clock, DOCS, PAPER, RAIN)
        editor.file, mac.played.front = killed.file, killed.front
        mac.played.on_a_call = killed.front == ZOOM
        await mac.begins(editor, browser)
        if killed.front == CODE:
            editor.comes_to_the_front()
        elif killed.front == CHROME:
            browser.comes_to_the_front(killed.page)
        await mac.passes(25 * MINUTE)
        now, breaks = mac.clock.unix_ms(), mac.parts.breaks
        marks = sorted(at for page in mac.parts.day.pages().values() for at in page.marks)
        assert all(after - before >= 10 * MINUTE_MS for before, after in pairwise(marks))
        said = [(one.reason, one.about) for one in mac.daemon.desk.helpfulness._spoken if one.about]
        assert len(said) == len(set(said)), "nothing is said twice within four hours"
        assert len(breaks._offers) <= 1 + breaks._offers[0].taken if breaks._offers else True
        told: Measured = mac.parts.following.of(0, now + 1)
        assert all(before.end <= after.start for before, after in pairwise(told.pieces))
        stays = mac.parts.today.stays()
        assert all(any(_covers(stay, piece.start, piece.end) for stay in stays) for piece in told.pieces)
        if killed.piece is not None:
            [goes_on] = [one for one in told.pieces if one.start <= killed.at <= one.end]
            assert abs(goes_on.start - killed.piece) <= 1, "it is still the same"
        await mac.ends()

    async def each(left: list[Left]) -> None:
        for killed in left:
            await goes_on(killed)

    left = in_played_time(day, within=60)
    assert len(left) > 15
    asyncio.run(each(left))


def _covers(stay: Stay, start: int, end: int) -> bool:
    """The line ends with a touch, and a piece with the look that has seen it."""

    return stay.start - 15_000 <= start and end <= stay.end + 15_000

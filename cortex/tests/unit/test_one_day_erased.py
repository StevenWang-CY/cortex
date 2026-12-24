"""One day is erased and nothing else is: here, at their other Mac, and in every file.

Somebody works on three days at two Macs, and whatever they touch has a word of its own for each day.
Then one of these days goes, and every byte that is left is searched for its words.
"""

from __future__ import annotations

import asyncio
import shutil
import signal
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date, datetime, time, timedelta
from itertools import count
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.views import PastDay
from cortex.link.books import SNAPSHOT_EVERY
from cortex.link.limits import SPOKE
from cortex.link.shared import Shared
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.suggesting.suggestions import LOOK
from cortex.tests.link.driver import until
from cortex.tests.support.claude import (
    ANSWER,
    KEY,
    NoKeychain,
    Reply,
    Server,
    message,
    stand_in,
    text,
)
from cortex.tests.support.linked import Patient, WholeMac, know_the_same, let_in
from cortex.tests.support.programs import Browser, Editor, Open

MINUTE = 60.0
MINUTE_MS = 60_000
HERE = ("goal", "file", "code", "error", "answer")
"""What has a word on each day at the Mac Studio: the goal, a file, what stands in it, an error, and
what Claude has said about that."""
THERE = ("there",)
"""And at the MacBook: the goal."""

Left = tuple[set[str], dict[str, PastDay], set[str]]
"""The words that can be read on the disk of a Mac, in whatever file, the pages that it tells, and the
goals that it offers."""


class Days:
    """Three of them, and each begins at nine in the morning. The last one is today. Whoever is
    ``alone`` has no MacBook."""

    def __init__(self, folder: Path, claude: Server, *, alone: bool) -> None:
        self.claude = claude
        self.studio, self.book = WholeMac(folder, "Mac Studio"), WholeMac(folder, "MacBook")
        self.relay = None if alone else Patient(folder)
        self.macs = [self.studio] if alone else [self.studio, self.book]
        now = datetime.now()
        self.dates = [now.date() - timedelta(days=ago) for ago in (3, 2, 1)]
        self._now = self._nine(1)
        for mac in self.macs:
            mac.clock.wall_unix_ms = self._now
        if self.relay is not None:
            self.relay.passes(self._now / 1000 - now.timestamp())

    async def begin(self, only: int = 3) -> None:
        """They live so many of them."""

        if self.relay is not None:
            await self.relay.start()
        for mac in self.macs:
            await mac.begins(planner=AnthropicPlanner)
        await self.studio.mac.switches_claude_on()
        await self.studio.mac.says_go_ahead(code=True)
        if self.relay is not None:
            await let_in(self.studio, self.book, self.relay.address)
        for number in range(1, only + 1):
            self._is(self._nine(number))
            await self._works_here(number)
            if self.relay is not None:
                self._is(self.studio.clock.unix_ms())
                await self._works_there(number)
                self._is(self.book.clock.unix_ms())
        self._is(max(self.studio.clock.unix_ms(), self._nine(3)))
        await self.settle()

    async def settle(self) -> None:
        """All Macs know the same, and it stands on their disks."""

        for mac in self.macs:
            await mac.sharing.settle()
        if self.relay is not None:
            await know_the_same(self.macs)

    async def starts_again(self, mac: WholeMac, **config: Any) -> None:
        await mac.dies()
        await mac.begins(planner=AnthropicPlanner, **config)

    async def are_over(self) -> None:
        for mac in self.macs:
            await mac.dies()
        if self.relay is not None:
            self.relay.end(signal.SIGKILL)

    # -- what the clocks show ----------------------------------------------

    def _nine(self, number: int) -> int:
        return round(datetime.combine(self.dates[number - 1], time(9)).timestamp() * 1000)

    def _is(self, moment: int) -> None:
        """It is so late now, for everybody."""

        if self.relay is not None:
            self.relay.passes((moment - self._now) / 1000)
        for mac in self.macs:
            mac.clock.passes((moment - mac.clock.unix_ms()) / 1000)
        self._now = moment

    # -- what they do ------------------------------------------------------

    async def _works_here(self, number: int) -> None:
        """In an editor, until an error stays and Claude is asked about it."""

        mac, word = self.studio, f"zq{number}"
        self.claude.replies = [Reply(message(text({**ANSWER, "headline": f"{word}answer"})))]
        if number == 2:
            # What they were at on the first day they take up once more, for a moment.
            await self._names(mac, "zq1goal")
            mac.clock.passes(1)
        await self._names(mac, f"{word}goal")
        editor = Editor(mac.clock, "", name=f"editor_{number}")
        editor.file = Open(f"/work/{word}file.py", 60, 88, code=f"{word}code = 1\n")
        await mac.mac.comes(editor)
        editor.comes_to_the_front()
        await mac.mac.passes(5 * MINUTE)
        mac.window.say("SAID_ACT", word="hard")
        editor.finds(f"{word}error", 88)
        await mac.mac.passes(LOOK)
        await mac.mac.passes(8 * MINUTE)
        if self.relay is not None:
            # Their other Mac and the relay hear only now where they are.
            await mac.is_used(12.0)
            await until(lambda: mac.parts.spending.may_speak().may)
            await mac.parts.suggestions.look()
        await until(lambda: mac.window.views and mac.window.card.title == f"{word}answer.")
        await self.stops(mac)
        await editor.goes()

    async def _works_there(self, number: int) -> None:
        await self._names(self.book, f"zq{number}there")
        await self.book.mac.passes(MINUTE)
        self.book.parts.sessions.look()
        await self.book.mac.passes(11 * MINUTE)
        await self.stops(self.book)

    async def _names(self, mac: WholeMac, goal: str) -> None:
        mac.window.say("GOAL_SET", title=goal)
        await until(lambda: {one.parts.goals.title for one in self.macs} == {goal})

    async def stops(self, mac: WholeMac) -> None:
        """They lock the screen, and all of it is written down."""

        mac.parts.sessions.look()
        mac.mac.played.locked = True
        mac.parts.day.look()
        mac.parts.sessions.look()
        await mac.parts.sessions.keep()
        await mac.parts.day.keep()
        mac.mac.played.locked = False


Begin = Callable[..., Awaitable[Days]]


@pytest.fixture
async def begin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Begin]:
    """The three days, up to the evening of the last one."""

    begun: list[Days] = []

    async def begin(*, alone: bool = False, **how: Any) -> Days:
        begun.append(days := Days(tmp_path, claude, alone=alone))
        await days.begin(**how)
        return days

    # No program in here says that it has forgotten something, and nobody waits for that.
    monkeypatch.setattr("cortex.services.keeping.forgetting.WITHIN", 0.01)
    async with Server() as claude:
        stand_in(monkeypatch, claude.address)
        NoKeychain(monkeypatch).keep("direct", KEY)
        try:
            yield begin
        finally:
            for days in begun:
                await days.are_over()


async def left_at(mac: WholeMac) -> Left:
    there = b"".join(path.read_bytes() for path in mac.folder.rglob("*") if path.is_file())
    words = (f"zq{number}{what}" for number in (1, 2, 3) for what in (*HERE, *THERE))
    pages = (await mac.parts.today.past(None)).days
    return (
        {word for word in words if word.encode() in there}, {page.date: page for page in pages},
        {*mac.parts.goals.recent()},
    )  # fmt: skip


def without(day: date, number: int, before: Left) -> Left:
    words, pages, goals = before
    return (
        {word for word in words if not word.startswith(f"zq{number}")},
        {name: page for name, page in pages.items() if name != day.isoformat()},
        {goal for goal in goals if not goal.startswith(f"zq{number}")},
    )


def happened(mac: WholeMac) -> list[str]:
    return [note.text for note in mac.parts.diagnostics.now().happened]


async def erases(mac: WholeMac, day: date) -> tuple[str, ...]:
    return await mac.parts.erasing.day(*await mac.parts.today.edges(day))


@pytest.mark.parametrize("how", ["both are there", "the other one is away", "linking is switched off"])
async def test_it_goes_on_both_macs_and_the_days_beside_it_are_whole(begin: Begin, how: str) -> None:
    days = await begin()
    second, studio, book = days.dates[1], days.studio, days.book
    before = [await left_at(mac) for mac in days.macs]
    assert before[0][0] >= {f"zq2{what}" for what in (*HERE, *THERE)}
    left = [without(second, 2, one) for one in before]
    if how == "the other one is away":
        await book.dies()
    elif how == "linking is switched off":
        await days.starts_again(studio, link={"enabled": False})
    said = await erases(studio, second)
    assert (await left_at(studio))[0] == left[0][0], "at once, wherever the other one is"
    if how == "the other one is away":
        assert "MacBook erases it as soon as it is back." in said
        # By then the relay has thrown away the letters, and hands over what they add up to.
        long_ago = studio.clock.unix_ms() - 30 * 24 * 60 * MINUTE_MS
        for number in range(SNAPSHOT_EVERY):
            marks = {(studio.link.mac, long_ago + number): SPOKE}
            await studio.link.share(lambda *_, marks=marks: Shared(marks=marks))
        await days.starts_again(book)
    elif how == "linking is switched off":
        assert (
            "Your other Macs hear of it only when linking is switched on again. Erase it there, too."
        ) in said
        await days.starts_again(studio)
    await until(lambda: second not in book.parts.day.pages())
    await days.settle()
    assert [[note for note in happened(mac) if "day was erased" in note] for mac in days.macs] == [
        [], ["One day was erased, as on another of your Macs."],
    ]  # fmt: skip
    for _ in range(2):
        assert [await left_at(mac) for mac in days.macs] == left
        for mac in days.macs:
            await days.starts_again(mac)
        await days.settle()
        assert not any("erased" in note for mac in days.macs for note in happened(mac)), "it is done"


@pytest.mark.parametrize("linking", ["is on", "is switched off"])
async def test_nothing_is_left_of_yesterday_before_anything_has_happened_today(
    begin: Begin, linking: str
) -> None:
    """What they have said last was said then: the goal, and that it is hard going."""

    days = await begin(only=2)
    yesterday = days.dates[1]
    left = [without(yesterday, 2, await left_at(mac)) for mac in days.macs]
    if linking == "is switched off":
        await days.starts_again(days.studio, link={"enabled": False})
    await erases(days.studio, yesterday)
    assert (await left_at(days.studio))[0] == left[0][0]
    if linking == "is switched off":
        await days.starts_again(days.studio)
    await until(lambda: yesterday not in days.book.parts.day.pages())
    await days.settle()
    assert [await left_at(mac) for mac in days.macs] == left
    for mac in days.macs:
        assert "zq2" not in str(mac.parts.today.view()) and not mac.parts.following.stands().hard


async def test_two_that_are_erased_at_the_same_time_both_go(begin: Begin) -> None:
    """One at each Mac, and they touch."""

    days = await begin()
    first, second, third = days.dates
    before = [await left_at(mac) for mac in days.macs]
    await asyncio.gather(erases(days.studio, first), erases(days.book, second))
    await until(lambda: all(mac.parts.day.pages().keys() == {third} for mac in days.macs))
    await days.settle()
    assert [await left_at(mac) for mac in days.macs] == [
        without(first, 1, without(second, 2, one)) for one in before
    ]


@pytest.mark.parametrize("apart", [-4, 0, 4])
async def test_of_today_it_is_what_was_so_far_and_they_go_on_from_there(
    begin: Begin, apart: int
) -> None:
    """Also at the other Mac, whose clock is some minutes off, and where they are just now."""

    days = await begin()
    third, studio, book = days.dates[2], days.studio, days.book
    left = [without(third, 3, await left_at(mac)) for mac in days.macs]
    book.clock.wall_unix_ms += apart * MINUTE_MS
    await book.mac.passes(3 * MINUTE)
    studio.clock.passes(3 * MINUTE)
    moment = book.clock.unix_ms()
    await erases(studio, third)
    await until(lambda: third not in book.parts.day.pages())
    await days.settle()
    assert [await left_at(mac) for mac in days.macs] == [
        (words | {"zq3there"}, pages, goals | {"zq3there"}) for words, pages, goals in left
    ], "the goal that holds goes on, and nothing else"

    await book.mac.passes(15 * MINUTE)
    studio.clock.passes(15 * MINUTE)
    await days.stops(book)
    await days.settle()
    drawn = [(await left_at(mac))[1][third.isoformat()].table for mac in days.macs]
    [stroke], [same] = (table.strokes for table in drawn)
    assert (stroke.start, stroke.end) == (same.start, same.end)
    # It begins with their last touch, and that may be the press itself.
    assert moment - 12_000 <= stroke.start and stroke.end - stroke.start >= 10 * MINUTE_MS
    [session] = (await book.parts.sessions.of(third)).reports
    assert (session.goal_title, session.start_time.timestamp() * 1000) == ("zq3there", stroke.start)
    assert [(one.goal, one.start) for one in studio.parts.macs.goals_of(third)] == [("zq3there", stroke.start)]


async def test_a_change_can_be_taken_back_until_its_own_day_is_erased(begin: Begin) -> None:
    days = await begin(alone=True)
    _, yesterday, today = days.dates
    window, browser = days.studio.window, Browser(days.studio.clock)
    await days.studio.mac.comes(browser)
    await days.studio.mac.passes(LOOK)
    await window.press("do")
    await window.sees("done")
    assert "One tab in Chrome may stay open." not in await erases(days.studio, yesterday)
    await days.studio.mac.passes(LOOK)
    assert window.card.phase == "done"
    browser.hang()
    await window.press("undo")
    assert "One tab in Chrome may stay open." in await erases(days.studio, today)
    await days.studio.mac.passes(LOOK)
    assert window.card.phase == "gone" and len(browser.addresses) == 1


class Killed(BaseException):
    """Nobody catches it, and nothing is written after it."""


def dies_at(mac: WholeMac, step: int) -> None:
    """Its process ends when it is about to write for the so many-th time from now on."""

    database, left = mac.mac.daemon.home.database, step
    writes = database.transaction

    async def transaction(*what: Any, **how: Any) -> Any:
        nonlocal left
        left -= 1
        if left <= 0:
            raise Killed
        return await writes(*what, **how)

    database.transaction = transaction  # type: ignore[method-assign]


async def test_whenever_cortex_is_killed_meanwhile_the_next_start_brings_it_to_an_end(
    begin: Begin, tmp_path: Path
) -> None:
    days = await begin(alone=True)
    studio, second = days.studio, days.dates[1]
    before = await left_at(studio)
    left = without(second, 2, before)
    await studio.dies()
    kept = studio.folder
    for step in count(1):
        studio.folder = tmp_path / str(step)
        shutil.copytree(kept, studio.folder)
        await days.starts_again(studio)
        dies_at(studio, step)
        try:
            await erases(studio, second)
            break
        except Killed:
            await days.starts_again(studio)
        # Nobody has heard what they want before it is written down.
        assert await left_at(studio) == (left if step > 1 else before), step
        await studio.dies()
        shutil.rmtree(studio.folder)
    assert step > 5 and await left_at(studio) == left
    await days.starts_again(studio)
    assert not studio.parts.erasing._days, "nobody has to do it once more"

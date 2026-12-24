"""Whatever goes on, a pause ends it: nobody is spoken to, nobody looks at anything, and what comes
after it begins there."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME, TERMINAL
from cortex.tests.support.programs import Browser, Editor, until
from cortex.tests.support.somebody import DOCS, HERE, MINUTE, PAPER, RAIN, SHOP, ZOOM

MORNING = round(datetime(2026, 12, 21, 9, tzinfo=UTC).timestamp() * 1000)
NOT_ABOUT_THEM = {"others_see_it", "microphone_in_use"}
"""What a Mac may be asked in a pause: whether others see its screen."""


class Desk(Mac):
    def __init__(self, folder: Path) -> None:
        super().__init__(folder, clock=FakeClock(wall_unix_ms=MORNING, mono_ns=10**15), calendar=HERE)
        self.editor = Editor(self.clock, "/work/shop/src/parser.py", 22, 58, repository=SHOP)
        self.browser = Browser(self.clock, DOCS, PAPER, RAIN)

    @property
    def now(self) -> int:
        return self.clock.unix_ms()

    async def writes(self, minutes: float) -> None:
        self.editor.comes_to_the_front()
        await self.passes(minutes * MINUTE)

    async def is_shown(self, title: str) -> None:
        await until(lambda: self.window.views and title in self.window.card.title)


@pytest.fixture
async def desk(tmp_path: Path) -> AsyncIterator[Desk]:
    desk = Desk(tmp_path)
    await desk.begins(desk.editor, desk.browser)
    desk.window.say("GOAL_SET", title="Write the parser")
    await desk.writes(30)
    yield desk
    await desk.ends()


# -- what may go on ------------------------------------------------------------


async def _nothing(desk: Desk) -> None:
    pass


async def _something_waits(desk: Desk) -> None:
    desk.touched = 4.0
    desk.editor.finds("Expected 1 positional argument", 44, source="Pyright", code="reportCallIssue")
    await desk.writes(21)
    assert desk.parts.suggestions.has_something_to_say


async def _a_card(desk: Desk) -> None:
    desk.editor.finds("Expected 1 positional argument", 44, source="Pyright", code="reportCallIssue")
    await desk.writes(21)
    await desk.is_shown("The same error")


async def _something_was_done(desk: Desk) -> None:
    await _a_card(desk)
    await desk.window.press("do")
    await desk.window.sees("done")


async def _a_break(desk: Desk) -> None:
    await desk.writes(130)
    await desk.is_shown("without a break")


async def _ten_minutes_of_quiet(desk: Desk) -> None:
    await _a_break(desk)
    await desk.window.press("do")
    await until(lambda: desk.parts.quiet.on)


async def _the_breathing_screen(desk: Desk) -> None:
    await _a_break(desk)
    await desk.window.press("breathe")
    await until(lambda: desk.window.told("BREATHING_SCREEN"))


async def _a_call(desk: Desk) -> None:
    desk.editor.comes_to_the_front(gone=True)
    desk.played.front, desk.played.on_a_call = ZOOM, True
    await desk.passes(5 * MINUTE)


async def _it_is_hard_going(desk: Desk) -> None:
    desk.window.say("SAID_ACT", word="hard")
    await until(lambda: desk.parts.following.their_word() is not None)
    await desk.passes(MINUTE)


async def _a_film(desk: Desk) -> None:
    desk.editor.comes_to_the_front(gone=True)
    desk.played.front, desk.touched = CHROME, 90.0
    desk.browser.comes_to_the_front(RAIN.title)
    await desk.passes(5 * MINUTE)


async def _nobody_is_there(desk: Desk) -> None:
    desk.touched, desk.played.locked = None, True
    await desk.passes(8 * MINUTE)


async def _a_glance(desk: Desk) -> None:
    """The camera is open for a moment, to see whether they are still there."""

    await desk.chooses(look_if_there=True)
    desk.editor.comes_to_the_front(gone=True)
    desk.played.front = CHROME
    desk.browser.comes_to_the_front(PAPER.title)
    await desk.passes(12 * MINUTE)
    desk.touched, desk.eyes.somebody = None, None
    await desk.passes(MINUTE)
    await until(lambda: desk.eyes.is_open)


async def _a_page_is_open(desk: Desk) -> None:
    desk.window.say("PAGE_WATCH", page="focus", on=True)
    await desk.window.hears("FOCUS_VIEW")


STATES = {
    "nothing": _nothing, "something waits": _something_waits, "a card": _a_card,
    "something was done": _something_was_done, "a break": _a_break,
    "ten minutes of quiet": _ten_minutes_of_quiet, "the breathing screen": _the_breathing_screen,
    "a call": _a_call, "it is hard going": _it_is_hard_going, "a film": _a_film,
    "nobody is there": _nobody_is_there, "a glance": _a_glance, "a page is open": _a_page_is_open,
}  # fmt: skip


@pytest.mark.parametrize("state", STATES.values(), ids=STATES)
async def test_it_ends_there_and_goes_on_afterwards(
    desk: Desk, state: Callable[[Desk], Awaitable[None]]
) -> None:
    await state(desk)
    await desk.pauses("pause", 60)
    await until(lambda: desk.parts.quiet.paused and not desk.eyes.is_open)
    began, marks = desk.now, len(desk.window.day.table.marks)
    asked = desk.editor.asked, desk.browser.asked
    desk.played.asked.clear()
    # They go on with something else, and Cortex takes note of nothing.
    desk.played.on_a_call = desk.played.locked = False
    desk.played.front, desk.touched = TERMINAL, 2.0
    desk.browser.comes_to_the_front(RAIN.title)
    desk.editor.says_step("failed")
    await desk.passes(25 * MINUTE)
    assert set(desk.played.asked) <= NOT_ABOUT_THEM
    assert (desk.editor.asked, desk.browser.asked) == asked
    assert not desk.parts.suggestions.has_something_to_say
    assert len(desk.window.day.table.marks) == marks, "nothing was said"
    assert desk.window.card.phase in ("done", "gone") if desk.window.views else True

    await desk.pauses("resume")
    ended = desk.now
    desk.editor.file.diagnostics.clear()
    desk.touched, desk.played.front = 12.0, "com.microsoft.VSCode"
    desk.browser.comes_to_the_front()
    await desk.writes(25)
    told = desk.parts.following.of(0, desk.now + 1)
    stays = desk.parts.today.stays()
    for one in (*told.pieces, *stays):
        assert one.end <= began + 1_000 or one.start >= ended - 15_000, "nobody looked in between"
    assert not any(began < five.at <= ended for five in told.readings)
    assert (told.pieces[-1].start >= ended - 15_000, stays[-1].start >= ended - 15_000) == (True, True)

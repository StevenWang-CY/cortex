"""From something that happens on the screen to a card, a press, and an undo.

The daemon is real, with its server, its desk, its journal and its database. The desktop,
a browser and an editor are connected to it, and somebody works at them. Only the clock,
the hands on the keyboard and Claude are played.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from functools import partial
from pathlib import Path

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import InterventionConfig
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.libs.schemas.views import SuggestionView
from cortex.services import parts
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Facts
from cortex.services.suggesting.suggestions import LOOK
from cortex.services.suggesting.writer import ClaudeWriter
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME
from cortex.tests.support.programs import Browser, Editor, Tab, until

MINUTE = 60.0
PARSER = "/work/shop/parser.py"
DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")
PYRIGHT = "https://github.com/microsoft/pyright/blob/main/docs/configuration.md#reportCallIssue"
VIDEO = Tab(2, "Ten hours of rain", "https://www.youtube.com/watch?v=1", "video")


class Claude:
    """Writes what a test tells it to, or nothing for ever."""

    transport_state = "ready"

    def __init__(self, answer: Callable[[Facts], InterventionPlan] | None) -> None:
        self.answer = answer
        self.told: list[Facts] = []

    async def write_plan(self, facts: Facts, context: TaskContext) -> InterventionPlan:
        self.told.append(facts)
        if self.answer is None:
            await asyncio.Event().wait()
        assert self.answer is not None
        return self.answer(facts)


class Day(Mac):
    """Somebody at a Mac with a browser, an editor and Cortex."""

    def __init__(
        self, folder: Path, patch: pytest.MonkeyPatch, claude: Claude | None, mode: str,
        clock: FakeClock | None,
    ) -> None:  # fmt: skip
        if claude is not None:
            patch.setattr(parts, "ClaudeWriter", partial(ClaudeWriter, patience=0.05))
        super().__init__(
            folder, clock=clock, claude=claude,  # type: ignore[arg-type]
            intervention=InterventionConfig(execution_mode=mode),
        )  # fmt: skip
        self.editor = Editor(self.clock, PARSER)
        self.browser = Browser(self.clock, DOCS, VIDEO)

    async def an_error_appears(self) -> None:
        """They work on the file for a while, and then there is an error in it."""

        await self.passes(MINUTE)
        self.editor.finds("'str' object is not callable", 88, source="Pyright", code="reportCallIssue")
        await self.passes(LOOK)

    @property
    def cards(self) -> list[SuggestionView]:
        """What the desktop has shown."""

        return self.window.cards

    @property
    def spoken(self) -> tuple[int, int]:
        """How often Cortex spoke, and on how many of them somebody has taken it up."""

        spoken = self.daemon.desk.helpfulness.spoken()
        return spoken.times, spoken.taken


Begin = Callable[..., Awaitable[Day]]


@pytest.fixture
async def begin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Begin]:
    days: list[Day] = []

    async def begin(claude: Claude | None = None, mode: str = "authorized") -> Day:
        day = Day(tmp_path, monkeypatch, claude, mode, days[-1].clock if days else None)
        await day.begins(day.editor, day.browser)
        days.append(day)
        if claude is not None:
            await day.switches_claude_on()
        return day

    yield begin
    for day in days:
        await day.ends()


# -- an error ---------------------------------------------------------------


async def test_an_error_a_card_a_press_and_an_undo(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(7.8 * MINUTE)
    assert day.cards == []
    await day.passes(LOOK)
    [card] = day.cards
    assert card.title == "The same error for eight minutes."
    assert card.text.casefold() == "parser.py, line 88: 'str' object is not callable."
    assert day.browser.cards == day.editor.cards == [card], "all of them show the same"

    before = day.browser.addresses
    await day.window.press("do")
    await day.window.sees("done")
    [opened] = [address for address in day.browser.addresses if address not in before]
    assert opened == PYRIGHT

    await day.window.press("undo")
    await day.window.sees("undone")
    assert day.browser.addresses == before
    await until(lambda: day.spoken == (1, 1))
    await day.passes(30 * MINUTE)
    assert len(day.cards) == 1, "nothing is said twice about the same thing"


async def test_it_can_be_pressed_and_undone_in_the_browser_too(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    before = day.browser.addresses
    await day.browser.press("do")
    # What carries it out is the browser itself, and it is heard while the daemon does this.
    await day.browser.sees("done")
    assert len(day.browser.addresses) == len(before) + 1
    await day.browser.press("undo")
    await day.window.sees("undone")
    assert day.browser.addresses == before


async def test_pressed_twice_it_is_done_once(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    before = day.browser.addresses
    card = day.window.card
    await day.window.press("do", card)
    await day.browser.press("do", card)
    await day.window.sees("done")
    assert len(day.browser.addresses) == len(before) + 1


async def test_while_it_is_quiet_it_waits(begin: Begin) -> None:
    day = await begin()
    await day.pauses("quiet", 20)
    await day.an_error_appears()
    await day.passes(18 * MINUTE)
    assert day.cards == []
    await day.passes(2 * MINUTE)
    [card] = day.cards
    assert card.title.startswith("The same error for ")
    assert card.title != "The same error for eight minutes."


async def test_while_it_is_quiet_what_gets_done_needs_no_card(begin: Begin) -> None:
    day = await begin()
    await day.pauses("quiet", 20)
    await day.an_error_appears()
    await day.passes(18 * MINUTE)
    day.editor.file.diagnostics.clear()
    await day.passes(20 * MINUTE)
    assert day.cards == []


async def test_during_a_pause_nobody_is_asked_and_no_time_counts(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(4 * MINUTE)
    await day.pauses()
    asked = day.editor.asked, day.browser.asked
    await day.passes(15 * MINUTE)
    assert (day.editor.asked, day.browser.asked) == asked
    await day.pauses("resume")
    await day.passes(3 * MINUTE)
    assert day.cards == []
    await day.passes(1.5 * MINUTE)
    [card] = day.cards
    assert card.title == "The same error for eight minutes."


async def test_a_pause_takes_an_open_card_away(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    offered = day.window.card
    await day.pauses()
    await day.window.sees("gone")
    await day.browser.sees("gone")
    day.window.say(
        "SUGGESTION_ACT", id=offered.id, act="do", manifest_sha256=offered.manifest_sha256,
        step_ids=offered.step_ids, request_id="late",
    )  # fmt: skip
    await day.passes(MINUTE)
    assert day.browser.addresses == [DOCS.address, VIDEO.address]
    assert day.spoken == (1, 0)


async def test_a_pause_leaves_what_was_done_and_its_undo(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    before = day.browser.addresses
    await day.window.press("do")
    await day.window.sees("done")
    await day.pauses()
    assert len(day.browser.addresses) == len(before) + 1
    await day.window.press("undo")
    await day.window.sees("undone")
    assert day.browser.addresses == before


async def test_not_now_turns_it_down_and_keeps_quiet_for_a_while(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    await day.window.press("not_now")
    held = day.parts.quiet.now
    assert held is not None and held.kind == "quiet"
    assert held.until == day.clock.unix_ms() + 15 * MINUTE * 1000
    await until(lambda: day.window.day.quieted is not None)
    assert day.spoken == (1, 0)
    assert day.browser.addresses == [DOCS.address, VIDEO.address]


async def test_a_card_nobody_answers_goes_away_by_itself(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    await day.passes(5 * MINUTE)
    await day.window.sees("gone")
    await day.browser.sees("gone")
    assert day.spoken == (1, 0)


async def test_a_browser_that_does_not_answer_in_time_has_to_take_it_back(begin: Begin) -> None:
    """Nobody knows whether it opened the page. Once it goes on, the page is not there."""

    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    before = day.browser.addresses
    day.browser.hang()
    await day.window.press("do")
    await day.waits(MINUTE)
    await day.window.sees("undoing")
    day.browser.go_on()
    card = await day.window.sees("nothing")
    assert card.text == "Chrome did not answer in time."
    assert day.browser.addresses == before


async def test_whoever_has_just_come_back_is_not_called_silent(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It gets a minute for its answer, however long ago somebody has pressed Undo."""

    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    await day.window.press("do")
    await day.window.sees("done")
    await day.browser.goes()
    away = await day.window.press("undo")
    assert away.text.startswith("Chrome isn’t connected.")
    await day.waits(3 * MINUTE)

    # It is there again, and does nothing about what it is told.
    monkeypatch.setattr(day.browser.participant, "undo", lambda _: None)
    await day.browser.comes(day.daemon.server)
    before = len(day.window.views)
    await day.waits(1)
    await until(lambda: "connected" not in day.window.card.text)
    assert (day.window.card.phase, day.window.card.text) == ("undoing", "One moment.")
    await day.waits(MINUTE)
    await until(lambda: "Chrome has not answered yet." in day.window.card.text)
    said = [view.text for view in day.window.views[before:]]
    assert "answered" not in " ".join(said[:-1])


async def test_to_ask_why_is_not_to_agree(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    assert (await day.window.press("why")).phase == "proposed"
    assert day.browser.addresses == [DOCS.address, VIDEO.address]
    assert day.spoken == (1, 0)


async def test_whoever_asks_claude_about_the_card_asks_about_what_is_on_it(begin: Begin) -> None:
    day = await begin()
    assert day.parts.what_was_noticed() is None
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    facts = day.parts.what_was_noticed()
    assert facts is not None
    assert facts.headline == day.window.card.title
    assert facts.summary == "parser.py, line 88: 'str' object is not callable"
    await day.window.press("close")
    assert day.parts.what_was_noticed() is None


async def test_what_is_only_to_be_shown_cannot_be_pressed(begin: Begin) -> None:
    day = await begin(mode="suggest_only")
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    [card] = day.cards
    assert card.phase == "proposed" and card.main is None
    await day.window.press("do", card)
    assert day.browser.addresses == [DOCS.address, VIDEO.address]


async def test_whoever_switches_doing_on_can_press_the_card_that_is_there(begin: Begin) -> None:
    day = await begin(mode="suggest_only")
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    assert (await day.chooses(execution_mode="authorized"))["execution_mode"] == "authorized"
    await day.passes(LOOK)
    await until(lambda: day.window.card.main is not None)
    await day.window.press("do")
    await day.window.sees("done")


async def test_a_card_goes_at_once_when_its_reason_is_switched_off(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    assert day.window.card.phase == "proposed"
    await day.chooses(reasons_off=["adrift"])
    assert day.window.card.phase == "proposed", "that is not what it is about"
    await day.chooses(reasons_off=["adrift", "same error"])
    await until(lambda: day.window.card.phase == "gone", within=1)
    await day.passes(30 * MINUTE)
    assert len(day.cards) == 1


async def test_switched_off_suggestions_end_at_once(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    await day.chooses(suggestions=False)
    await day.window.sees("gone")
    await day.passes(30 * MINUTE)
    assert len(day.cards) == 1
    await day.chooses(keyboard_and_mouse=False)
    asked = day.editor.asked, day.browser.asked
    await day.passes(30 * MINUTE)
    assert (day.editor.asked, day.browser.asked) == asked, "nobody wants to know it any more"


# -- a goal, and ten minutes of videos --------------------------------------


async def test_a_goal_and_ten_minutes_of_videos(begin: Begin) -> None:
    day = await begin()
    day.window.say("GOAL_SET", title="finish the parser")
    await until(lambda: day.window.day.title == "finish the parser")
    await day.passes(5 * MINUTE)
    day.played.front = CHROME
    day.browser.shows(VIDEO.title)
    day.touched = 400.0  # a video takes no key
    await day.passes(13.8 * MINUTE)
    assert day.cards == [], "ten minutes, and nobody interrupts a film right then"
    await day.passes(MINUTE / 2)
    [card] = day.cards
    assert card.title == "Fourteen minutes on youtube.com."
    assert card.text == "On now: finish the parser."
    assert card.why[-1] == "It waited four minutes for a good moment."

    day.editor.file.path = "/work/shop/notes.md"
    await day.window.press("do")
    await day.window.sees("done")
    assert day.editor.file.path == PARSER
    await day.window.press("undo")
    await day.window.sees("undone")
    assert day.editor.file.path == "/work/shop/notes.md"
    await until(lambda: day.spoken == (1, 1))


async def test_what_waits_is_said_when_they_go_on_to_something_else(begin: Begin) -> None:
    day = await begin()
    day.window.say("GOAL_SET", title="finish the parser")
    await until(lambda: day.window.day.title == "finish the parser")
    await day.passes(5 * MINUTE)
    day.played.front = CHROME
    day.browser.comes_to_the_front(VIDEO.title)
    day.touched = 400.0
    await day.passes(11 * MINUTE)
    assert day.cards == []
    another = Tab(3, "Eleven hours of rain", "https://www.youtube.com/watch?v=2", "video")
    day.browser.tabs.append(another)
    day.touched = 4.0  # they have picked the next one
    day.browser.comes_to_the_front(another.title)
    await day.passes(LOOK)
    [card] = day.cards
    assert card.title == "Eleven minutes on youtube.com."
    assert "waited" not in " ".join(card.why)


async def test_without_a_goal_nobody_minds(begin: Begin) -> None:
    day = await begin()
    await day.passes(5 * MINUTE)
    day.played.front = CHROME
    day.browser.shows(VIDEO.title)
    await day.passes(60 * MINUTE)
    assert day.cards == []


async def test_nobody_is_asked_while_nobody_is_there(begin: Begin) -> None:
    day = await begin()
    await day.passes(MINUTE)
    asked = day.editor.asked, day.browser.asked
    day.touched = 600.0
    await day.passes(60 * MINUTE)
    assert (day.editor.asked, day.browser.asked) == asked


# -- Claude -----------------------------------------------------------------


def _written(facts: Facts, *steps: SuggestedAction) -> InterventionPlan:
    return InterventionPlan(
        level="overlay_only",
        headline="Something named str hides the type.",
        situation_summary="A variable has the name str.",
        primary_focus="Built-in names",
        micro_steps=[MicroStep.model_validate({"text": "Built-in names"})],
        ui_plan=UIPlan.model_validate({}),
        suggested_actions=list(steps),
    )


def well(facts: Facts) -> InterventionPlan:
    address = "https://docs.python.org/3/library/functions.html"
    return _written(facts, SuggestedAction(action_type="open_url", target=address, label="Built-ins"))


def refuse(facts: Facts) -> InterventionPlan:
    raise PlannerError("refusal")


async def test_claude_writes_a_better_plan(begin: Begin) -> None:
    claude = Claude(well)
    day = await begin(claude)
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    [card] = day.cards
    [facts] = claude.told
    assert facts.headline == "The same error for eight minutes."
    assert card.title == "Something named str hides the type."
    assert facts.reasons[0] in " ".join(card.why), "the reasons are still those of the rule"
    before = day.browser.addresses
    await day.window.press("do")
    await day.window.sees("done")
    assert day.browser.addresses == [*before, "https://docs.python.org/3/library/functions.html"]
    await day.window.press("undo")
    await day.window.sees("undone")
    assert day.browser.addresses == before


@pytest.mark.parametrize("answer", [_written, refuse, None], ids=["no step", "fails", "hangs"])
async def test_if_claude_cannot_the_rule_speaks_for_itself(
    begin: Begin, answer: Callable[[Facts], InterventionPlan] | None
) -> None:
    claude = Claude(answer)
    day = await begin(claude)
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    assert len(claude.told) == 1
    [card] = day.cards
    assert card.title == "The same error for eight minutes."
    before = day.browser.addresses
    await day.window.press("do")
    await day.window.sees("done")
    await day.window.press("undo")
    await day.window.sees("undone")
    assert day.browser.addresses == before


async def test_claude_is_not_asked_while_nobody_may_be_spoken_to(begin: Begin) -> None:
    claude = Claude(well)
    day = await begin(claude)
    await day.pauses("quiet", 60)
    await day.an_error_appears()
    await day.passes(30 * MINUTE)
    assert claude.told == []


# -- a restart in between ---------------------------------------------------


async def test_what_was_done_can_still_be_undone_after_a_restart(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.passes(8 * MINUTE)
    before = day.browser.addresses
    await day.window.press("do")
    card = await day.window.sees("done")
    await day.ends()

    after = await begin()
    after.browser.tabs, after.browser.front = day.browser.tabs, day.browser.front
    after.browser.kept = day.browser.kept
    after.browser.wake()
    assert (after.window.card.id, after.window.card.phase) == (card.id, "done")
    await after.window.press("undo")
    await after.window.sees("undone")
    assert after.browser.addresses == before
    await until(lambda: after.spoken == (1, 1))


async def test_a_pause_a_goal_and_the_settings_are_still_there_after_a_restart(
    begin: Begin,
) -> None:
    day = await begin()
    day.window.say("GOAL_SET", title="finish the parser")
    await day.chooses(reasons_off=["scattered"], break_after_minutes=75)
    await day.pauses()
    await until(lambda: day.window.day.quieted is not None)
    told = day.window.day.quieted
    await day.ends()

    after = await begin()
    assert after.window.day.quieted == told
    await after.pauses("resume")
    await until(lambda: after.window.day.title == "finish the parser")
    kept = after.settings["settings"]
    assert (kept["reasons_off"], kept["break_after_minutes"]) == (["scattered"], 75)

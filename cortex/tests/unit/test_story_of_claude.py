"""Claude writes the card, or is asked from it. From what is on the screen to what goes, and back.

The daemon is real, with its settings, its card and its database, and so is the library that sends.
A small server stands in the place of the provider. Only the clock and the hands are played.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.views import RequestView, WentView
from cortex.services import claude
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.suggesting.suggestions import LOOK
from cortex.tests.support.claude import (
    ANSWER,
    CODE,
    KEY,
    NEVER,
    NOTHING,
    NoKeychain,
    Reply,
    Server,
    message,
    refused,
    stand_in,
    text,
)
from cortex.tests.support.http import asking
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME
from cortex.tests.support.programs import Browser, Editor, Open, Tab, Window, until

MINUTE = 60.0
PARSER = "/work/shop/parser.py"
PYRIGHT = "https://github.com/microsoft/pyright/blob/main/docs/configuration.md#reportCallIssue"
DOCS = Tab(1, "str.split", "https://docs.python.org/3/library/stdtypes.html", "documentation")
VIDEO = Tab(2, "Ten hours of rain", "https://www.youtube.com/watch?v=1", "video")
RULE, CLAUDE = "The same error for eight minutes.", "A name hides the function str."
WROTE = f"{ANSWER['summary']} Written by Claude."
EVERYTHING = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}
PRICE = 1_200 * 2 + 180 * 10
NO_KEY = Reply(refused("authentication_error"), 401)


class Day(Mac):
    """Somebody at a Mac with an editor, a browser and Cortex, who has a key from Anthropic."""

    def __init__(self, folder: Path, server: Server, clock: FakeClock | None) -> None:
        super().__init__(folder, clock=clock, planner=AnthropicPlanner)
        self.server = server
        self.http: httpx.AsyncClient
        self.editor = Editor(self.clock, PARSER)
        self.browser = Browser(self.clock, DOCS, VIDEO)

    async def an_error_appears(self, file: str = PARSER, line: int = 88, code: str = "") -> None:
        """They work on the file for a while, and then there is an error in it for eight minutes."""

        self.editor.file = Open(file, line - max(0, code.count("\n") - 1), line, code=code)
        await self.passes(MINUTE)
        self.editor.finds("'str' object is not callable", line, code="reportCallIssue", source="Pyright")
        await self.passes(LOOK)
        await self.passes(8 * MINUTE)

    async def is_asked_about(self, **how: Any) -> RequestView:
        """They press "Ask Claude" on the card, and read what would go."""

        await self.an_error_appears(**how)
        await self.window.press("ask")
        return await self.request("shown")

    def presses_send(self, view: RequestView) -> None:
        self.window.say("REQUEST_ACT", act="send", about=view.about, id=view.id)

    async def what_went(self, *, forget: bool = False) -> WentView:
        before = len(self.window.told("WENT_VIEW"))
        self.window.say("REQUEST_WENT", "question_1", forget=forget)
        return WentView.model_validate(await self.window.hears("WENT_VIEW", before + 1))

    async def first_line(self) -> str:
        """What Settings says about Claude."""

        before = len(self.window.told("CLAUDE_VIEW"))
        self.window.say("REQUEST_CLAUDE", "question_2")
        return str((await self.window.hears("CLAUDE_VIEW", before + 1))["title"])

    @property
    def words(self) -> list[str]:
        """What has arrived at the other end."""

        return [arrived.body["messages"][0]["content"] for arrived in self.server.seen]


Begin = Callable[..., Awaitable[Day]]


@pytest.fixture
async def begin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Begin]:
    ends: list[Callable[[], Awaitable[object]]] = []
    days: list[Day] = []

    async def begin(*replies: Reply) -> Day:
        server = days[-1].server if days else await Server().__aenter__()
        if not days:
            stand_in(monkeypatch, server.address)
            NoKeychain(monkeypatch).keep("direct", KEY)
            ends.append(server.__aexit__)
        server.replies = list(replies)
        day = Day(tmp_path / "data", server, days[-1].clock if days else None)
        days.append(day)
        await day.begins(day.editor, day.browser)
        door = asking(day.daemon)
        day.http = await door.__aenter__()
        ends.extend((lambda: door.__aexit__(None, None, None), day.ends, day.parts.claude.close))
        if not day.parts.settings.now.claude:
            await day.switches_claude_on()
        await day.parts.claude.ready()
        assert day.parts.claude.state == "ready"
        return day

    yield begin
    for end in reversed(ends):
        await end()


# -- "Go ahead" ----------------------------------------------------------------


async def test_with_go_ahead_the_card_comes_with_what_claude_wrote(begin: Begin) -> None:
    day = await begin(Reply())
    example = await day.says_go_ahead()
    assert day.server.seen == [], "an example never goes"
    await day.an_error_appears()
    [card] = day.window.cards
    assert (card.title, card.text) == (CLAUDE, WROTE)
    assert (card.main and card.main.label, card.steps[0].where) == ("Open it", "docs.python.org")
    assert "ask" not in [choice.act for choice in card.asides]
    [reason] = card.why
    assert reason.startswith("The error came up at "), "not why the rule would open its own page"
    [words] = day.words
    assert words.split("\n") == [
        RULE, "parser.py, line 88 (Pyright, reportCallIssue): 'str' object is not callable",
        "Cortex would open reportCallIssue in the Pyright manual, github.com.",
    ]  # fmt: skip
    assert "/work/shop" not in words and words != example.words

    went = await day.what_went()
    assert went.text == "To Claude Sonnet 5.6 at Anthropic, for less than a cent in all."
    [row] = went.rows
    assert (row.title, row.words) == (RULE, words)
    assert row.line.endswith("It is on the card.")
    assert row.came == "You had not read it. This came back, for less than one cent:"
    assert row.reply.startswith(CLAUDE)
    assert day.browser.told("REQUEST_VIEW") == day.browser.told("WENT_VIEW") == []


async def test_the_list_says_what_became_of_each(begin: Begin) -> None:
    day = await begin(Reply(), Reply(), Reply(message(text(NOTHING))))
    await day.chooses(suggestions_an_hour=6)
    await day.says_go_ahead()

    async def last() -> str:
        """Behind where it was, and when."""

        return (await day.what_went()).rows[0].line.split(". ", 2)[2]

    await day.an_error_appears()
    await day.browser.press("do")
    await day.browser.sees("done")
    assert await last() == "You opened it."
    await day.passes(30 * MINUTE)
    await day.an_error_appears("/work/shop/lexer.py", 12)
    await day.window.press("not_now")
    assert await last() == "You passed over it."
    await day.pauses("resume")
    await day.passes(30 * MINUTE)
    await day.an_error_appears("/work/shop/tree.py", 40)
    assert await last() == "Cortex’s own step came instead."


async def test_it_still_holds_after_a_restart(begin: Begin) -> None:
    first = await begin()
    await first.says_go_ahead()
    again = await begin(Reply())
    await again.an_error_appears()
    assert again.window.cards[0].title == CLAUDE


async def test_without_go_ahead_nothing_goes(begin: Begin) -> None:
    day = await begin(Reply())
    await day.an_error_appears()
    [card] = day.window.cards
    assert (card.title, day.server.seen) == (RULE, [])
    assert "Written by Claude." not in card.text
    assert (await day.what_went()).rows == ()


async def test_a_pause_that_is_pressed_while_it_is_on_its_way_breaks_it_off(begin: Begin) -> None:
    day = await begin(NEVER)
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    await day.pauses()
    await writing
    await day.server.is_left()
    assert day.window.views == [], "and nothing is said"
    went = await day.what_went()
    assert went.rows[0].came == "You had not read it. It was broken off."
    assert went.text.endswith("for five cents at most."), "nobody will ever know what it was"


async def test_taken_back_while_it_is_on_its_way_the_rule_speaks_for_itself(begin: Begin) -> None:
    day = await begin(NEVER, Reply())
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    await day.chooses(claude_ahead=None)
    await writing
    await day.server.is_left()
    assert day.window.cards[0].title == RULE
    assert len(day.server.seen) == 1


async def test_an_answer_that_comes_too_late_is_thrown_away(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(claude.Claude.__init__.__kwdefaults__, "patience", 1.0)  # type: ignore[index]
    day = await begin(Reply(held=True))
    await day.says_go_ahead()
    await day.an_error_appears()
    [card] = day.window.cards
    assert card.title == RULE
    day.server.let_go()
    planner: Any = day.parts.claude._planner
    await until(lambda: not planner._on_the_way)
    [row] = (await day.what_went()).rows
    assert row.line.endswith("Cortex’s own step came instead.")
    assert "The answer came too late, for less than one cent, and was thrown away." in row.came
    assert (row.reply, day.parts.spending.spent().micros) == ("", PRICE)
    assert day.window.card.title == RULE


async def test_if_claude_knows_nothing_better_nobody_asks_it_again(begin: Begin) -> None:
    day = await begin(Reply(message(text(NOTHING))))
    await day.says_go_ahead()
    await day.an_error_appears()
    [card] = day.window.cards
    assert card.title == RULE
    assert "ask" not in [choice.act for choice in card.asides], "it has been asked about this one"


async def test_what_is_over_when_the_answer_comes_is_not_said_any_more(begin: Begin) -> None:
    """They have found it themselves while Claude wrote."""

    day = await begin(Reply(held=True))
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    day.editor.file.diagnostics.clear()
    day.server.let_go()
    await writing
    assert day.window.cards == []
    [row] = (await day.what_went()).rows
    assert row.line.endswith("It was over before anything could be shown.")


async def test_a_lid_that_was_closed_meanwhile_ends_it(begin: Begin) -> None:
    """For the event loop no time has gone by. For them it is three hours later."""

    day = await begin(Reply(held=True))
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    day.clock.sleep(3 * 3_600_000)
    day.server.let_go()
    await writing
    assert all(card.title != CLAUDE for card in day.window.cards)
    [row] = (await day.what_went()).rows
    assert "The answer came too late" in row.came


async def test_after_a_refusal_nothing_goes_unread_and_settings_says_so(begin: Begin) -> None:
    day = await begin(NO_KEY, NO_KEY, Reply())
    await day.chooses(suggestions_an_hour=6)
    await day.says_go_ahead()
    assert await day.first_line() == "Claude is asked beforehand."
    await day.an_error_appears()
    assert day.window.cards[0].title == RULE
    assert await day.first_line() == "Anthropic does not take the key."
    await day.window.press("not_now")
    await day.pauses("resume")
    await day.passes(30 * MINUTE)
    await day.an_error_appears("/work/shop/lexer.py", 12)
    assert [one.method for one in day.server.seen] == ["POST", "GET"], "only about the key"
    assert len((await day.what_went()).rows) == 1
    # A request that they send themselves goes all the same, and its answer says that it works.
    await day.window.press("ask")
    day.presses_send(await day.request("shown"))
    await day.request("gone")
    assert day.window.card.title == CLAUDE
    assert await day.first_line() == "Claude is asked beforehand."


@pytest.mark.parametrize("what", ["they press Pause", "others begin to look"])
async def test_what_comes_between_while_the_key_is_asked_about_keeps_it_here(
    begin: Begin, what: str
) -> None:
    """The request has not left by then, so nobody could break it off. It is asked at the last moment
    whether it may go."""

    day = await begin(NO_KEY, Reply({"id": "claude", "type": "model"}, held=True), Reply())
    await day.chooses(suggestions_an_hour=6)
    await day.says_go_ahead()
    await day.an_error_appears()
    await day.window.press("not_now")
    await day.pauses("resume")
    await day.passes(30 * MINUTE)
    writing = asyncio.create_task(day.an_error_appears("/work/shop/lexer.py", 12))
    await until(lambda: len(day.server.seen) == 2)
    if what == "they press Pause":
        await day.pauses()
    else:
        day.played.mirrored = True
        day.parts.today.look_now()
    day.server.let_go()
    await writing
    assert [one.method for one in day.server.seen] == ["POST", "GET"]
    assert len((await day.what_went()).rows) == (1 if what == "they press Pause" else 0)


async def test_what_was_said_to_one_key_is_never_said_of_the_next(begin: Begin) -> None:
    """They paste another one, and look at the page while Anthropic is asked about it."""

    day = await begin(NO_KEY)
    await day.says_go_ahead()
    await day.an_error_appears()
    day.server.replies = [Reply({"id": "claude", "type": "model"}, held=True)]
    day.window.say("SETTINGS_SYNC", new_key=True)
    await until(lambda: len(day.server.seen) == 2)
    assert await day.first_line() == "Claude is asked beforehand."
    day.server.let_go()
    await until(lambda: day.window.told("CLAUDE_VIEW")[-1]["came"] == "works")


async def test_a_second_suggestion_within_the_same_hour_asks_nobody(begin: Begin) -> None:
    """Claude is asked only after the gate has let a suggestion through."""

    day = await begin(Reply(), Reply())
    await day.chooses(suggestions_an_hour=1)
    await day.says_go_ahead()
    await day.an_error_appears()
    await day.window.press("not_now")
    await day.pauses("resume")
    await day.an_error_appears("/work/shop/lexer.py", 12)
    assert len(day.window.cards) == len(day.server.seen) == 1


async def test_whoever_types_on_while_claude_writes_costs_no_second_request(begin: Begin) -> None:
    day = await begin(Reply(held=True), Reply())
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    day.touched = 0.5
    day.played.was_left(0.5)
    day.server.let_go()
    await writing
    assert day.window.cards == [], "their hands were at work"
    day.touched = 12.0
    await day.passes(LOOK)
    assert day.window.cards[0].title == CLAUDE
    assert len(day.server.seen) == 1


async def test_what_came_back_is_thrown_away_together_with_the_permission(begin: Begin) -> None:
    """Claude had written while they typed on, and the card was still waiting for a moment."""

    day = await begin(Reply(held=True), Reply())
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    day.touched = 0.5
    day.played.was_left(0.5)
    day.server.let_go()
    await writing
    assert day.window.cards == []
    await day.chooses(claude_ahead=None)
    day.touched = 12.0
    await day.passes(LOOK)
    assert day.window.cards[0].title == RULE
    assert len(day.server.seen) == 1


async def test_while_others_see_the_screen_nothing_goes_unread(begin: Begin) -> None:
    day = await begin(Reply())
    await day.says_go_ahead()
    day.played.mirrored = True
    await day.an_error_appears()
    assert day.server.seen == []


async def test_go_ahead_is_over_when_somebody_else_would_get_it(begin: Begin) -> None:
    day = await begin(Reply())
    await day.says_go_ahead()
    told = await day.chooses(claude_through="vertex")
    assert told["settings"]["claude_ahead"] is None
    assert told["troubles"]["claude_ahead"] == (
        "“Go ahead” was for Anthropic. It ended when you chose Google Vertex AI."
    )
    await day.chooses(claude_through="direct")
    await day.parts.claude.ready()
    await day.an_error_appears()
    assert (day.window.cards[0].title, day.server.seen) == (RULE, [])


async def test_go_ahead_is_over_when_the_code_would_go_along_and_nobody_has_read_that(
    begin: Begin,
) -> None:
    day = await begin(Reply(), Reply())
    await day.chooses(suggestions_an_hour=6)
    await day.says_go_ahead()
    told = await day.chooses(claude_code=True)
    assert told["settings"]["claude_ahead"] is None
    assert "without the code in sight" in told["troubles"]["claude_ahead"]
    # Once they have read one with it, it goes along. Without it, less goes than they have allowed.
    await day.says_go_ahead(code=True)
    await day.an_error_appears(code=CODE)
    assert day.words[-1].endswith("88      return str(count)")
    await day.window.press("not_now")
    await day.pauses("resume")
    assert (await day.chooses(claude_code=False))["settings"]["claude_ahead"] is not None
    await day.passes(30 * MINUTE)
    await day.an_error_appears("/work/shop/lexer.py", 88, CODE)
    assert len(day.words) == 2 and "return str(count)" not in day.words[-1]


async def test_an_example_that_is_gone_is_no_permission(begin: Begin) -> None:
    day = await begin()
    day.window.say("REQUEST_ACT", act="go ahead", id="ask_" + "x" * 40)
    await until(lambda: day.settings["refused"])
    assert day.settings["refused"] == {
        "claude_ahead": "The example was no longer there. Read another one"
    }
    assert day.settings["settings"]["claude_ahead"] is None


async def test_about_where_somebody_is_claude_hears_nothing(begin: Begin) -> None:
    """Only they know why they watch a video, and which goal they have is their own business."""

    day = await begin(Reply())
    await day.says_go_ahead(code=True)
    day.window.say("GOAL_SET", title="finish the parser")
    await until(lambda: day.window.day.title == "finish the parser")
    await day.passes(5 * MINUTE)
    day.played.front = CHROME
    day.browser.shows(VIDEO.title)
    day.touched = 400.0
    await day.passes(21 * MINUTE)
    [card] = day.window.cards
    assert card.title == "Twenty minutes on youtube.com."
    assert "ask" not in [choice.act for choice in card.asides]
    assert (day.server.seen, (await day.what_went()).rows) == ([], ())


# -- "Ask Claude" ----------------------------------------------------------------


async def test_somebody_asks_claude_from_the_card_in_the_browser(begin: Begin) -> None:
    """The desktop shows what would go. Nothing goes before they have pressed there."""

    day = await begin(Reply())
    await day.chooses(claude_code=True)
    await day.an_error_appears(code=CODE)
    before = day.browser.card
    assert [choice.label for choice in before.asides] == ["Not now", "Ask Claude", "Why this?"]
    await day.browser.press("ask")
    view = await day.request("shown")
    assert day.browser.told("REQUEST_VIEW") == [], "in the browser there is not a word of it"
    assert (view.about, view.send) == (before.id, "Send it once")
    assert view.words.startswith(f"{RULE}\nparser.py, line 88") and "count = row[1]" in view.words
    assert day.server.seen == []

    day.presses_send(view)
    await day.request("gone")
    assert day.words == [view.words]
    after = day.browser.card
    assert (after.id, after.title, after.text) == (before.id, CLAUDE, WROTE)
    assert after.manifest_sha256 != before.manifest_sha256
    addresses = day.browser.addresses
    await day.browser.press("do", before)
    assert day.browser.addresses == addresses, "the old card says something else"
    await day.browser.press("do")
    await day.browser.sees("done")
    assert day.browser.addresses[-1] == ANSWER["page"]
    [row] = (await day.what_went()).rows
    assert row.line.endswith("You opened it.") and row.came.startswith("You had read it.")


async def test_the_switch_in_the_window_changes_what_stands_there(begin: Begin) -> None:
    day = await begin(Reply())
    without = await day.is_asked_about(code=CODE)
    assert "count = row[1]" not in without.words
    await day.chooses(claude_code=True)
    await until(lambda: "count = row[1]" in day.window.told("REQUEST_VIEW")[-1]["words"])
    day.presses_send(without)
    assert (await day.request("failed")).text == "The suggestion is over by now."
    assert day.server.seen == [], "that one had other words"


async def test_what_was_taken_for_a_secret_goes_only_if_somebody_has_read_it(begin: Begin) -> None:
    day = await begin(Reply())
    await day.says_go_ahead(code=True)
    await day.an_error_appears(code=f'client = connect("{KEY}")')
    [card] = day.window.cards
    assert (card.title, day.server.seen) == (RULE, []), "nobody had read it"
    await day.window.press("ask")
    view = await day.request("shown")
    assert "[REDACTED:ANTHROPIC_KEY]" in view.words and KEY not in view.words
    assert view.secret == "One secret was taken out."
    day.presses_send(view)
    await day.request("gone")
    assert day.window.card.title == CLAUDE


async def test_whoever_takes_the_step_of_cortex_meanwhile_finds_the_answer_in_settings(
    begin: Begin,
) -> None:
    day = await begin(Reply(held=True))
    view = await day.is_asked_about()
    day.presses_send(view)
    await until(lambda: day.server.seen)
    await day.browser.press("do")
    day.server.let_go()
    answer = await day.request("failed")
    assert answer.title == "The suggestion is over."
    [row] = (await day.what_went()).rows
    assert row.reply.startswith(CLAUDE)
    await day.browser.sees("done")
    assert day.browser.addresses[-1] == PYRIGHT


async def test_a_pause_takes_the_request_off_the_screen(begin: Begin) -> None:
    day = await begin()
    view = await day.is_asked_about()
    await day.pauses()
    assert (await day.request("gone")).about == view.about
    day.presses_send(view)
    await day.request("failed")
    assert day.server.seen == []


async def test_a_request_goes_from_the_screen_once_somebody_else_would_get_it(begin: Begin) -> None:
    """It says how long they keep it, and that is not so any more."""

    day = await begin()
    view = await day.is_asked_about()
    await day.chooses(claude_through="vertex")
    assert (await day.request("gone")).about == view.about
    day.presses_send(view)
    await day.request("failed")
    assert day.server.seen == []


async def test_without_a_window_nobody_can_ask(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    assert "ask" in [choice.act for choice in day.browser.card.asides]
    await day.window.press("ask")
    await day.request("shown")
    await day.window.goes()
    await until(lambda: day.parts.asking.documents() == ())
    await day.parts.card.look_again()
    await until(lambda: "ask" not in [choice.act for choice in day.browser.card.asides])


@pytest.mark.parametrize("change", [{"dollars_a_day": 0.01}, {"claude": False}])
async def test_nobody_is_offered_what_cannot_be_done(begin: Begin, change: dict[str, Any]) -> None:
    """At the limit, or while Claude is off, the button would only lead to a window that says no."""

    day = await begin()
    await day.an_error_appears()
    assert "ask" in [choice.act for choice in day.window.card.asides]
    await day.chooses(**change)
    await day.parts.card.look_again()
    await until(lambda: "ask" not in [choice.act for choice in day.window.card.asides])


# -- the list --------------------------------------------------------------------


async def test_the_list_can_be_forgotten_and_goes_with_everything_else(begin: Begin) -> None:
    day = await begin(Reply(), Reply())
    await day.chooses(suggestions_an_hour=6)
    for program in (day.browser, day.editor):
        # Nobody waits for them to forget something as well.
        await program.goes()
    await day.comes(day.editor)
    for file, forget in (
        (PARSER, lambda: day.what_went(forget=True)),
        ("/work/shop/lexer.py", lambda: day.http.post("/storage/delete", json=EVERYTHING)),
    ):
        day.presses_send(await day.is_asked_about(file=file))
        await day.request("gone")
        [row] = (await day.what_went()).rows
        assert row.title == RULE
        await day.window.press("not_now")
        await day.pauses("resume")
        await day.passes(30 * MINUTE)
        await forget()
        assert (await day.what_went()).rows == ()


@pytest.mark.parametrize("what", ["Erase it", "Erase everything"])
async def test_what_waits_for_its_second_attempt_does_not_go_once_all_of_it_is_forgotten(
    begin: Begin, monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    """Otherwise it would go, and the list would say that nothing did."""

    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.3, 0.3))
    day = await begin(Reply(refused("overloaded_error"), 529), Reply())
    await day.browser.goes()
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: len(day.server.seen) == 1)
    if what == "Erase it":
        assert (await day.what_went(forget=True)).rows == ()
    else:
        await day.daemon.home.maintenance.erase(("all",))
    await writing
    await asyncio.sleep(0.4)
    assert len(day.server.seen) == 1
    assert (await day.what_went()).rows == ()


async def test_what_is_on_its_way_is_broken_off_once_all_of_it_is_forgotten(begin: Begin) -> None:
    """Otherwise the card would have what Claude wrote, and the list would say that nothing went."""

    day = await begin(Reply(held=True))
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: day.server.seen)
    assert (await day.what_went(forget=True)).rows == ()
    day.server.let_go()
    await writing
    assert day.window.cards[0].title == RULE
    assert (await day.what_went()).rows == ()


async def test_a_request_that_is_on_the_screen_goes_with_everything_else(begin: Begin) -> None:
    day = await begin()
    view = await day.is_asked_about()
    assert RULE in view.words
    await day.daemon.home.maintenance.erase(("all",))
    assert (await day.request("gone")).words == ""
    day.presses_send(view)
    await day.request("failed")
    assert day.server.seen == []


async def test_nobody_remembers_what_claude_wrote_before_everything_was_erased(
    begin: Begin,
) -> None:
    """Otherwise it would be on the card once more, or nobody would ask about it for hours."""

    day = await begin(Reply(), Reply())
    await day.says_go_ahead()
    await day.an_error_appears()
    assert len(day.server.seen) == 1
    await day.daemon.home.maintenance.erase(("all",))
    await day.an_error_appears()
    await day.passes(2 * MINUTE)
    assert len(day.server.seen) == 2


async def test_what_went_before_everything_was_erased_on_another_mac_goes_here_too(
    begin: Begin,
) -> None:
    """What somebody has asked here since then is theirs to keep."""

    day = await begin(Reply(), Reply())
    await day.chooses(suggestions_an_hour=6)
    day.presses_send(await day.is_asked_about())
    await day.request("gone")
    await day.window.press("not_now")
    await day.pauses("resume")
    await day.passes(30 * MINUTE)
    moment = day.clock.unix_ms()
    day.presses_send(await day.is_asked_about(file="/work/shop/lexer.py", line=12))
    await until(lambda: len(day.server.seen) == 2)
    await day.request("gone")
    assert len((await day.what_went()).rows) == 2
    await day.daemon.home.maintenance.erase_between(0, moment)
    [row] = (await day.what_went()).rows
    assert "lexer.py, line 12" in row.words


async def test_a_window_that_comes_later_is_told_how_it_stands(begin: Begin) -> None:
    day = await begin()
    view = await day.is_asked_about()
    another = Window("desktop_2")
    await day.comes(another)
    told = RequestView.model_validate(await another.hears("REQUEST_VIEW"))
    assert (told.id, told.words) == (view.id, view.words)


async def test_while_others_see_the_screen_the_list_is_not_told(begin: Begin) -> None:
    day = await begin()
    day.played.mirrored = True
    told = await day.what_went()
    assert (told.rows, told.title) == ((), "Others may see this screen.")

"""Claude writes the card, or is asked from it. From what is on the screen to what goes, and back.

The daemon is real, with its settings, its desk and its database, and so is the library that sends.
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
from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.libs.schemas.views import RequestView, WentView
from cortex.services import parts
from cortex.services.llm_engine import create_llm_client
from cortex.services.suggesting.suggestions import LOOK
from cortex.services.suggesting.writer import ClaudeWriter
from cortex.tests.support.claude import (
    ANSWER,
    KEY,
    NEVER,
    STEP,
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
from cortex.tests.support.programs import Browser, Editor, Open, Tab, Window, until

MINUTE = 60.0
PARSER = "/work/shop/parser.py"
PYRIGHT = "https://github.com/microsoft/pyright/blob/main/docs/configuration.md#reportCallIssue"
RULE, CLAUDE = "The same error for eight minutes.", "A name hides the function str."
CONFIRMED = "SEND PREVIEWED CONTEXT ONCE"
EVERYTHING = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}
PRICE = 1_200 * 2 + 180 * 10


class Day(Mac):
    """Somebody at a Mac with an editor, a browser and Cortex, who has a key from Anthropic."""

    def __init__(self, folder: Path, server: Server, clock: FakeClock | None) -> None:
        super().__init__(folder, clock=clock, planner=create_llm_client)
        self.server = server
        self.http: httpx.AsyncClient
        self.editor = Editor(self.clock, PARSER)
        self.browser = Browser(self.clock, Tab(1, "Rain", "https://www.youtube.com/watch?v=1"))

    async def an_error_appears(self, file: str = PARSER, line: int = 88, code: str = "") -> None:
        """They work on the file for a while, and then there is an error in it for eight minutes."""

        self.editor.file = Open(file, 70, 110, code=code)
        await self.passes(MINUTE)
        self.editor.finds("'str' object is not callable", line, code="reportCallIssue", source="Pyright")
        await self.passes(LOOK)
        await self.passes(8 * MINUTE)

    async def says_go_ahead(self, **kinds: bool) -> RequestView:
        """They read an example, with these kinds of things in it, and say "Go ahead"."""

        body = {"selection": {"noticed": True, **kinds}, "example": True}
        example = RequestView.model_validate(
            (await self.http.post("/privacy/context/preview/current", json=body)).json()
        )
        self.window.say("SETTINGS_SYNC", go_ahead=example.id)
        await until(lambda: self.settings["settings"]["claude_ahead"] or self.settings["refused"])
        return example

    async def sends(self, view: RequestView) -> RequestView:
        body = {"preview_id": view.id, "confirmation_phrase": CONFIRMED}
        answer = await self.http.post("/privacy/context/confirm", json=body)
        return RequestView.model_validate(answer.json())

    async def asks_of_themselves(self) -> None:
        """They look at a request in Settings, and send it."""

        body = {"selection": {"noticed": True}}
        shown = await self.http.post("/privacy/context/preview/current", json=body)
        assert (await self.sends(RequestView.model_validate(shown.json()))).phase == "answered"

    async def request(self, phase: str) -> RequestView:
        """What the window for requests shows, once it is of this phase."""

        await until(lambda: self._requests and self._requests[-1].phase == phase)
        return self._requests[-1]

    @property
    def _requests(self) -> list[RequestView]:
        return [RequestView.model_validate(view) for view in self.window.told("REQUEST_VIEW")]

    async def provider(self, name: str = "direct") -> dict[str, Any]:
        """What Settings hears when somebody opens the page."""

        before = len(self.window.told("TEST_PROVIDER_RESULT"))
        self.window.say("TEST_PROVIDER", "question_2", provider=name)
        return dict(await self.window.hears("TEST_PROVIDER_RESULT", before + 1))

    async def what_went(self, *, forget: bool = False) -> WentView:
        """What went to Claude."""

        before = len(self.window.told("WENT_VIEW"))
        self.window.say("REQUEST_WENT", "question_1", forget=forget)
        return WentView.model_validate(await self.window.hears("WENT_VIEW", before + 1))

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
        assert await day.parts.claude.state() == "ready"
        return day

    yield begin
    for end in reversed(ends):
        await end()


# -- "Go ahead" ----------------------------------------------------------------


async def test_with_go_ahead_the_card_comes_with_what_claude_wrote(begin: Begin) -> None:
    day = await begin(Reply())
    example = await day.says_go_ahead(editor_metadata=True)
    assert example.words not in day.words and day.server.seen == []
    await day.an_error_appears()
    [card] = day.window.cards
    assert (card.title, card.text) == (CLAUDE, ANSWER["summary"])
    assert (card.main and card.main.label, card.steps[0].where) == ("Open it", "docs.python.org")
    assert "ask" not in [choice.act for choice in card.asides]
    assert card.why[0].startswith("The error came up at "), "the reasons are those of the rule"
    [words] = day.words
    assert RULE in words and "File: parser.py" in words and "/work/shop" not in words

    went = await day.what_went()
    [row] = went.rows
    assert (row.title, row.words, row.came) == ("The same error", words, "This came back:")
    assert row.line == (
        "To Claude Sonnet 5.6 at Anthropic, for less than one cent. You had not read it."
    )
    assert row.reply.startswith(CLAUDE)
    assert day.browser.told("REQUEST_VIEW") == day.browser.told("WENT_VIEW") == []


async def test_it_still_holds_after_a_restart(begin: Begin) -> None:
    first = await begin()
    await first.says_go_ahead()
    again = await begin(Reply())
    await again.an_error_appears()
    assert again.window.cards[0].title == CLAUDE


async def test_without_go_ahead_nothing_goes(begin: Begin) -> None:
    day = await begin(Reply())
    await day.an_error_appears()
    assert (day.window.cards[0].title, day.server.seen) == (RULE, [])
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
    [row] = (await day.what_went()).rows
    assert row.came == "It was broken off."
    assert "for five cents at most" in row.line, "nobody will ever know what it was"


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
    monkeypatch.setattr(parts, "ClaudeWriter", lambda *args: ClaudeWriter(*args, patience=1.5))
    day = await begin(Reply(held=True))
    await day.says_go_ahead()
    await day.an_error_appears()
    [card] = day.window.cards
    assert card.title == RULE
    day.server.let_go()
    await until(lambda: not day.parts.claude.client._inner._on_the_way)  # type: ignore[attr-defined]
    [row] = (await day.what_went()).rows
    assert (row.came, row.reply) == ("The answer came too late, and was thrown away.", "")
    assert day.parts.spending.spent().micros == PRICE
    assert day.window.card.title == RULE


async def test_an_answer_without_a_step_is_none(begin: Begin) -> None:
    nothing = {**ANSWER, "step": {**dict.fromkeys(STEP), "kind": "nothing"}}
    day = await begin(Reply(message(text(nothing))))
    await day.says_go_ahead()
    await day.an_error_appears()
    [card] = day.window.cards
    assert card.title == RULE
    assert "ask" not in [choice.act for choice in card.asides], "it knows nothing about this one"


async def test_settings_knows_what_was_last_said_to_the_key(begin: Begin) -> None:
    """Otherwise it would say that Claude writes each suggestion, and none of them ever did."""

    no_more = Reply(refused("authentication_error"), 401)
    day = await begin(no_more, Reply())
    await day.says_go_ahead()
    assert (await day.provider())["key"] is None, "nobody has asked anything with it yet"
    await day.an_error_appears()
    assert day.window.cards[0].title == RULE
    said = await day.provider()
    assert (said["key"], said["ok"]) == ("refused", True), "it is asked again the next time"
    assert (await day.provider("bedrock"))["key"] is None, "that would be another key"
    await day.asks_of_themselves()
    assert (await day.provider())["key"] == "works"


async def test_what_was_said_to_one_key_is_never_said_of_the_next(begin: Begin) -> None:
    """They paste another one, and look at the page while Anthropic is asked about it."""

    day = await begin(Reply(refused("authentication_error"), 401))
    await day.says_go_ahead()
    await day.an_error_appears()
    assert (await day.provider())["key"] == "refused"
    day.server.replies = [Reply({"data": [], "has_more": False}, held=True)]
    before = len(day.server.seen)
    day.window.say("SETTINGS_SYNC", new_key=True)
    await until(lambda: len(day.server.seen) > before)
    assert (await day.provider())["key"] is None
    day.server.let_go()
    await until(lambda: day.window.told("TEST_PROVIDER_RESULT")[-1]["key"] == "works")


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
        "“Go ahead” was for Anthropic. It ended when Google Vertex AI, wherever there is room took"
        " its place."
    )
    await day.chooses(claude_through="direct")
    await day.parts.claude.ready()
    await day.an_error_appears()
    assert (day.window.cards[0].title, day.server.seen) == (RULE, [])


async def test_an_example_that_is_gone_is_no_permission(begin: Begin) -> None:
    day = await begin()
    day.window.say("SETTINGS_SYNC", go_ahead="ctx_" + "x" * 40)
    await until(lambda: day.settings["refused"])
    assert list(day.settings["refused"]) == ["claude_ahead"]
    assert day.settings["settings"]["claude_ahead"] is None


# -- "Ask Claude" ----------------------------------------------------------------


def _kinds(*names: str) -> dict[str, bool]:
    return ContextSourceSelection(**dict.fromkeys(names, True)).model_dump()


async def test_somebody_asks_claude_from_the_card_in_the_browser(begin: Begin) -> None:
    """The desktop shows what would go. Nothing goes before they have pressed there."""

    day = await begin(Reply())
    await day.chooses(claude_kinds=_kinds("editor_metadata"))
    await day.an_error_appears()
    before = day.browser.card
    assert [choice.label for choice in before.asides] == ["Not now", "Ask Claude", "Why this?"]
    await day.browser.press("ask")
    view = await day.request("shown")
    assert day.browser.told("REQUEST_VIEW") == [], "in the browser there is not a word of it"
    assert (view.about, view.send) == (before.id, "Send it once")
    assert RULE in view.words and "File: parser.py" in view.words
    assert day.server.seen == []

    assert (await day.sends(view)).phase == "gone"
    assert day.words == [view.words]
    after = day.browser.card
    assert (after.id, after.title) == (before.id, CLAUDE)
    assert after.manifest_sha256 != before.manifest_sha256
    addresses = day.browser.addresses
    await day.browser.press("do", before)
    assert day.browser.addresses == addresses, "the old card says something else"
    await day.browser.press("do")
    await day.browser.sees("done")
    assert day.browser.addresses[-1] == STEP["address"]
    [row] = (await day.what_went()).rows
    assert row.line.endswith("You had read it.")


async def test_what_looked_like_a_secret_goes_only_if_somebody_has_read_it(begin: Begin) -> None:
    day = await begin(Reply())
    await day.says_go_ahead(editor_content=True)
    await day.an_error_appears(code=f'client = connect("{KEY}")')
    [card] = day.window.cards
    assert (card.title, day.server.seen) == (RULE, []), "nobody had read it"
    await day.chooses(claude_kinds=_kinds("editor_content"))
    await day.window.press("ask")
    view = await day.request("shown")
    assert "[REDACTED:ANTHROPIC_KEY]" in view.words and KEY not in view.words
    assert view.kinds[-1].note == "One secret was taken out"
    await day.sends(view)
    assert day.window.card.title == CLAUDE


async def test_whoever_agrees_to_the_rule_meanwhile_has_the_answer_in_words(begin: Begin) -> None:
    day = await begin(Reply(held=True))
    await day.an_error_appears()
    await day.window.press("ask")
    view = await day.request("shown")
    sending = asyncio.create_task(day.sends(view))
    await until(lambda: day.server.seen)
    await day.browser.press("do")
    day.server.let_go()
    answer = await sending
    assert answer.phase == "answered" and answer.reply is not None
    assert answer.reply.headline == CLAUDE
    await day.browser.sees("done")
    assert day.browser.addresses[-1] == PYRIGHT


async def test_a_pause_takes_the_request_off_the_screen(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.window.press("ask")
    view = await day.request("shown")
    await day.pauses()
    assert (await day.request("gone")).about == view.about
    assert (await day.sends(view)).phase == "failed"
    assert day.server.seen == []


async def test_a_request_goes_from_the_screen_once_somebody_else_would_get_it(begin: Begin) -> None:
    """It says who would, and that is not so any more."""

    day = await begin()
    await day.an_error_appears()
    await day.window.press("ask")
    view = await day.request("shown")
    await day.chooses(claude_through="vertex")
    assert (await day.request("gone")).about == view.about
    assert (await day.sends(view)).phase == "failed"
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


async def test_at_the_limit_nobody_can_ask(begin: Begin) -> None:
    day = await begin()
    await day.chooses(dollars_a_day=0.01)
    await day.an_error_appears()
    assert "ask" not in [choice.act for choice in day.window.card.asides]


# -- the list --------------------------------------------------------------------


async def test_the_list_can_be_forgotten_and_goes_with_everything_else(begin: Begin) -> None:
    day = await begin(Reply(), Reply())
    for program in (day.browser, day.editor):
        # Nobody waits for them to forget something as well.
        await program.goes()
    for forget in (
        lambda: day.what_went(forget=True),
        lambda: day.http.post("/storage/delete", json=EVERYTHING),
    ):
        await day.asks_of_themselves()
        [row] = (await day.what_went()).rows
        assert row.title == "A question of yours"
        await forget()
        assert (await day.what_went()).rows == ()


@pytest.mark.parametrize("what", ["Forget it", "Erase everything"])
async def test_what_waits_for_its_second_attempt_does_not_go_once_all_of_it_is_forgotten(
    begin: Begin, what: str
) -> None:
    """Otherwise it would go, and the list would say that nothing did."""

    busy = Reply(refused("overloaded_error"), 529, headers={"retry-after": "1"})
    day = await begin(busy, Reply())
    await day.browser.goes()
    await day.says_go_ahead()
    writing = asyncio.create_task(day.an_error_appears())
    await until(lambda: len(day.server.seen) == 1)
    if what == "Forget it":
        assert (await day.what_went(forget=True)).rows == ()
    else:
        await day.daemon.home.maintenance.erase(("all",))
    await writing
    await asyncio.sleep(1.2)
    assert len(day.server.seen) == 1
    assert (await day.what_went()).rows == ()


async def test_a_request_that_is_on_the_screen_goes_with_everything_else(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.window.press("ask")
    view = await day.request("shown")
    assert RULE in view.words
    await day.daemon.home.maintenance.erase(("all",))
    assert (await day.request("gone")).words == ""
    assert (await day.sends(view)).phase == "failed"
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
    await day.asks_of_themselves()
    await day.passes(MINUTE)
    moment = day.clock.unix_ms()
    await day.passes(MINUTE)
    await day.asks_of_themselves()
    assert len((await day.what_went()).rows) == 2
    await day.daemon.home.maintenance.erase_before(moment)
    [row] = (await day.what_went()).rows
    assert row.came == "This came back:"


async def test_a_window_that_comes_later_is_told_how_it_stands(begin: Begin) -> None:
    day = await begin()
    await day.an_error_appears()
    await day.window.press("ask")
    view = await day.request("shown")
    another = Window("desktop_2")
    await day.comes(another)
    told = RequestView.model_validate(await another.hears("REQUEST_VIEW"))
    assert (told.id, told.words) == (view.id, view.words)


async def test_while_others_see_the_screen_the_list_is_not_told(begin: Begin) -> None:
    day = await begin()
    day.played.mirrored = True
    told: Any = await day.what_went()
    assert (told.rows, told.withheld) == ((), True)

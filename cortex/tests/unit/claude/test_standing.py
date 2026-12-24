"""Somebody has said "Go ahead" to an example. What goes is what they said it to, or nothing."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from cortex.libs.config import settings
from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import route
from cortex.libs.ports.went import ANSWERED, LATE
from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import (
    ContextPreviewRequest,
    ContextPreviewResponse,
    ContextSourceSelection,
    Standing,
)
from cortex.services.llm_engine import anthropic_planner, create_llm_client
from cortex.services.llm_engine.client import FOR_A_CARD, PlannerError
from cortex.services.llm_engine.context_broker import (
    ExternalContextDisabledError,
    PreviewAuthorizationError,
    PrivacyAwarePlanner,
)
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.standing import Ahead, given, holds_for
from cortex.tests.support.claude import (
    AGREED,
    ANSWER,
    FACTS,
    KEY,
    NEVER,
    STEP,
    WORK,
    Desk,
    Reply,
    Sit,
    message,
    outbound,
    refused,
    text,
)

KINDS = ContextSourceSelection(noticed=True, editor_metadata=True)


def config(**changes: Any) -> LLMConfig:
    return LLMConfig(privacy=AGREED, **changes)


def said(config: LLMConfig, kinds: ContextSourceSelection = KINDS) -> Standing:
    """Somebody has read an example under this configuration, and has said "Go ahead"."""

    return Standing(
        given_at=5, kinds=kinds, revision=settings.TERMS, receiver=route(config).receiver
    )


# -- the permission as a value ----------------------------------------------


async def test_it_is_as_large_as_the_example_and_no_larger(sit: Sit) -> None:
    desk = await sit(provider="bedrock")
    client = create_llm_client(desk.config, spending=desk.money, book=desk.paper)
    assert isinstance(client, PrivacyAwarePlanner)

    async def example(kinds: ContextSourceSelection) -> ContextPreviewResponse:
        request = ContextPreviewRequest(task_context=WORK, selection=kinds, extra_context="a note")
        return await client.preview_external_request(request, facts=FACTS)

    standing = given(await example(KINDS), at=5)
    assert standing == said(config(provider="bedrock"))
    assert standing.receiver == "Amazon Bedrock, in the United States"
    assert holds_for(standing, config(provider="bedrock")) == ""
    # There is nobody to write a note, and without what was noticed there is nothing to ask about.
    with pytest.raises(ValidationError):
        given(await example(KINDS.model_copy(update={"extra_context": True})), at=5)
    with pytest.raises(ValueError, match="nothing to ask about"):
        given(await example(ContextSourceSelection(editor_content=True)), at=5)


def test_it_is_void_after_a_change_of_the_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    standing = said(config())
    monkeypatch.setattr(settings, "TERMS", "context-disclosure-v2")
    assert holds_for(standing, config()) == "other_terms"


@pytest.mark.parametrize(
    ("then", "now", "why"),
    [
        ({"provider": "direct"}, {"provider": "bedrock"}, "another_receiver"),
        ({"provider": "bedrock"}, {"provider": "vertex"}, "another_receiver"),
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "us-east-2"}},
            {"provider": "bedrock", "bedrock": {"aws_region": "eu-west-1"}},
            "another_receiver",
        ),
        (
            {"provider": "vertex", "google_region": "eu"},
            {"provider": "vertex", "google_region": "global"},
            "another_receiver",
        ),
        # Whoever has read "in the United States" gets nothing else than that.
        (
            {"provider": "bedrock", "bedrock": {"aws_region": "us-east-2"}},
            {"provider": "bedrock", "bedrock": {"aws_region": "us-west-2"}},
            "",
        ),
        ({"daily_cost_budget_usd": 1}, {"daily_cost_budget_usd": 5}, ""),
    ],
)
def test_it_is_void_if_somebody_else_would_get_it_or_elsewhere(
    then: dict[str, Any], now: dict[str, Any], why: str
) -> None:
    assert holds_for(said(config(**then)), config(**now)) == why


# -- what goes ---------------------------------------------------------------


class World:
    """Somebody who has said "Go ahead", with the real library and a server of ours."""

    def __init__(self, desk: Desk, kinds: ContextSourceSelection = KINDS) -> None:
        self.desk = desk
        self.said: Standing | None = said(desk.config, kinds)
        self.in_the_way = ""
        client = create_llm_client(
            desk.config, clock=desk.clock, spending=desk.money, book=desk.paper,
            ahead=Ahead(lambda: self.said, lambda: self.in_the_way),
        )  # fmt: skip
        assert isinstance(client, PrivacyAwarePlanner)
        self.client = client

    async def asks(
        self, context: TaskContext = WORK, facts: Facts = FACTS, within: float = FOR_A_CARD
    ) -> InterventionPlan:
        return await self.client.write_plan(facts, context, within=within)

    async def fails(self, *args: Any, **kwargs: Any) -> PlannerError:
        with pytest.raises(PlannerError) as error:
            await self.asks(*args, **kwargs)
        return error.value

    async def until_it_is_there(self) -> None:
        async with asyncio.timeout(5):
            while not self.desk.server.seen:
                await asyncio.sleep(0.005)

    async def settled(self) -> None:
        inner = self.client._inner
        async with asyncio.timeout(5):
            while getattr(inner, "_on_the_way", None):
                await asyncio.sleep(0.005)


Begin = Callable[..., Any]


@pytest.fixture
def begin(sit: Sit) -> Begin:
    async def begun(
        *replies: Reply, kinds: ContextSourceSelection = KINDS, **changes: Any
    ) -> World:
        return World(await sit(*replies, **changes), kinds)

    return begun


async def test_what_goes_is_what_was_agreed_to(begin: Begin) -> None:
    world = await begin(Reply())
    plan = await world.asks()
    assert plan.headline == ANSWER["headline"]
    [arrived] = world.desk.server.seen
    words = arrived.body["messages"][0]["content"]
    assert "The same error for eight minutes." in words and "File: parser.py" in words
    # Neither the code, nor the goal, nor the tabs, nor what is in front was among it.
    assert not any(other in words for other in ("str(row[1])", "finish the parser", "Rain", "In front"))
    [went] = world.desk.paper.went.values()
    assert (went.question.words, went.question.read, went.came) == (words, False, ANSWERED)
    assert went.answer.split("\n") == [
        "A name hides the function str.",
        "Another name for the variable in line 80 brings the function back.",
        "Open Built-in Functions, https://docs.python.org/3/library/functions.html",
    ]
    assert went.micros == world.desk.spent > 0


async def test_to_switch_claude_on_is_no_such_permission(begin: Begin) -> None:
    world = await begin(Reply())
    world.said = None
    error = await world.fails()
    assert isinstance(error, PreviewAuthorizationError)
    assert (error.reason, error.went) == ("context_preview_required", False)
    assert (world.desk.server.seen, world.desk.paper.went) == ([], {})


async def test_without_somebody_to_ask_nobody_can_have_said_it(sit: Sit) -> None:
    desk = await sit(Reply())
    client = create_llm_client(desk.config, spending=desk.money, book=desk.paper)
    with pytest.raises(PreviewAuthorizationError, match="context_preview_required"):
        await client.write_plan(FACTS, WORK)
    assert desk.server.seen == []


@pytest.mark.parametrize("why", ["paused", "others_can_see"])
async def test_nothing_goes_unread_while_it_is_paused_or_others_can_see(
    begin: Begin, why: str
) -> None:
    world = await begin(Reply())
    world.in_the_way = why
    error = await world.fails()
    assert (type(error), error.reason) == (PreviewAuthorizationError, why)
    assert world.desk.server.seen == []


async def test_if_it_no_longer_holds_nothing_goes(begin: Begin) -> None:
    """The settings end it at once. If they ever did not, it still would not go."""

    world = await begin(Reply())
    world.said = said(config(provider="bedrock"))
    assert (await world.fails()).reason == "another_receiver"
    world.said = Standing(
        given_at=5, kinds=ContextSourceSelection(user_goal=True), revision=settings.TERMS,
        receiver="Anthropic",
    )  # fmt: skip
    assert (await world.fails()).reason == "nothing_noticed"
    assert world.desk.server.seen == []


async def test_a_secret_in_the_text_stays_here_although_it_would_be_taken_out(begin: Begin) -> None:
    code = ContextSourceSelection(noticed=True, editor_content=True)
    world = await begin(Reply(), kinds=code)
    work = WORK.model_copy(deep=True)
    assert work.editor_context is not None
    work.editor_context.visible_code = f'client = connect("{KEY}")'
    error = await world.fails(work)
    assert (type(error), error.reason) == (PreviewAuthorizationError, "held_a_secret")
    noticed = Facts("It fails.", f"Refused: api_key={KEY}", ())
    assert (await world.fails(WORK, noticed)).reason == "held_a_secret"
    assert (world.desk.server.seen, world.desk.paper.went) == ([], {})
    # What is not among the kinds does not matter: it does not go anyway.
    names = await begin(Reply())
    await names.asks(work)


async def test_more_than_anybody_would_read_does_not_go(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = await begin(Reply())
    monkeypatch.setattr("cortex.services.llm_engine.context_broker._LONGEST", 100)
    assert (await world.fails()).reason == "too_long"
    assert world.desk.server.seen == []


async def test_nobody_looks_for_a_key_for_a_card(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS may ask the person for a password then, in the middle of their work."""

    world = await begin(Reply())
    inner: Any = world.client._inner
    inner._state, asked = "credentials_missing", world.desk.keychain.asked
    error = await world.fails()
    assert (type(error), error.reason) == (ExternalContextDisabledError, "credentials_missing")
    assert world.desk.keychain.asked == asked


# -- taking it back ----------------------------------------------------------


async def test_a_pause_that_is_pressed_while_it_is_on_its_way_breaks_it_off(begin: Begin) -> None:
    world = await begin(NEVER)
    asking = asyncio.create_task(world.fails())
    await world.until_it_is_there()
    world.in_the_way = "paused"
    world.client.break_off()
    error = await asking
    assert (error.reason, error.went) == ("broken_off", True)
    await world.desk.server.is_left()
    [went] = world.desk.paper.went.values()
    assert (went.came, went.answer) == ("broken_off", "")
    assert went.micros == world.desk.spent > 0, "nobody will ever know what it was"


async def test_what_has_not_left_when_it_is_taken_back_does_not_leave(begin: Begin) -> None:
    world = await begin(Reply())
    there, written, reserve = asyncio.Event(), asyncio.Event(), world.desk.money.reserve

    async def slowly(micros: int) -> bool:
        there.set()
        await written.wait()
        return bool(await reserve(micros))

    world.desk.money.reserve = slowly
    asking = asyncio.create_task(world.fails())
    await there.wait()
    world.said = None
    # Nobody has broken it off. It is asked once more, right before it would leave.
    written.set()
    error = await asking
    assert (error.reason, error.went) == ("broken_off", False)
    assert (world.desk.server.seen, world.desk.spent, world.desk.paper.went) == ([], 0, {})


async def test_a_pause_between_two_attempts_ends_it(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.2, 0.2))
    world = await begin(Reply(refused("overloaded_error"), 529), Reply())
    asking = asyncio.create_task(world.fails())
    await world.until_it_is_there()
    world.in_the_way = "paused"
    error = await asking
    assert (error.reason, error.first, error.went) == ("paused", "busy", True)
    assert len(world.desk.server.seen) == 1
    [went] = world.desk.paper.went.values()
    assert went.came == "busy", "that is what became of what went"


async def test_what_was_forgotten_between_two_attempts_does_not_go_again(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody has broken it off. It does not stand in the book any more, and that is enough."""

    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.2, 0.2))
    world = await begin(Reply(refused("overloaded_error"), 529), Reply())
    asking = asyncio.create_task(world.fails())
    await world.until_it_is_there()
    await world.settled()
    world.desk.paper.went.clear()
    error = await asking
    assert (error.reason, error.went) == ("busy", True), "that is what became of what went"
    assert (len(world.desk.server.seen), world.desk.paper.went) == (1, {})
    assert world.desk.spent == 0


async def test_a_late_one_is_broken_off_as_well(begin: Begin) -> None:
    world = await begin(NEVER)
    assert (await world.fails(within=1.0)).reason == "out_of_time"
    world.client.break_off()
    await world.desk.server.is_left()


async def test_what_somebody_has_read_and_sent_goes_on(sit: Sit) -> None:
    world = World(await sit(Reply(held=True)))
    request = ContextPreviewRequest(task_context=WORK, selection=KINDS)
    shown = await world.client.preview_external_request(request, facts=FACTS)
    sending = asyncio.create_task(
        world.client.confirm_external_request(shown.preview_id, shown.confirmation_phrase)
    )
    await world.until_it_is_there()
    world.said, world.in_the_way = None, "paused"
    world.client.break_off()
    world.desk.server.let_go()
    assert (await sending).headline == ANSWER["headline"]
    [went] = world.desk.paper.went.values()
    assert went.question.read


# -- a refusal that will not pass ----------------------------------------------

REFUSED = Reply(refused("authentication_error"), 401)
YES_IT_WORKS = Reply({"data": [], "has_more": False})
NO_MONEY = Reply(refused("billing_error", "Your credit balance is too low"), 402)
WILL_NOT_PASS = {
    "auth_error": REFUSED,
    "account_limit": NO_MONEY,
    "model_unavailable": Reply(refused("not_found_error"), 404),
    "retention_too_short": Reply(
        refused("invalid_request_error", "your organization must have data retention enabled"), 400
    ),
    "bad_request": Reply(refused("invalid_request_error"), 400),
}


async def test_after_a_refused_key_only_a_question_without_a_word_of_theirs_goes(
    begin: Begin,
) -> None:
    world = await begin(REFUSED, REFUSED, REFUSED)
    for _ in range(3):
        assert (await world.fails()).reason == "auth_error"
    first, *later = world.desk.server.seen
    assert first.method == "POST"
    assert [(one.method, one.body) for one in later] == [("GET", b"")] * 2
    assert len(world.desk.paper.went) == 1


async def test_once_the_key_is_taken_again_the_request_goes(begin: Begin) -> None:
    """The network of somebody's hotel had turned it away."""

    world = await begin(REFUSED, YES_IT_WORKS, Reply())
    assert (await world.fails()).went
    assert (await world.asks()).headline == ANSWER["headline"]
    assert [one.method for one in world.desk.server.seen] == ["POST", "GET", "POST"]


@pytest.mark.parametrize("why", [why for why in WILL_NOT_PASS if why != "auth_error"])
async def test_where_no_question_shows_it_nothing_goes_for_an_hour(begin: Begin, why: str) -> None:
    world = await begin(WILL_NOT_PASS[why], Reply())
    assert (await world.fails()).reason == why
    world.desk.clock.sleep(3_590_000)
    error = await world.fails()
    assert (error.reason, error.went) == (why, False)
    assert len(world.desk.server.seen) == 1
    world.desk.clock.sleep(20_000)
    await world.asks()
    assert len(world.desk.server.seen) == 2


async def test_at_amazon_nobody_can_ask_about_the_key_so_an_hour_has_to_do(begin: Begin) -> None:
    world = await begin(REFUSED, Reply(), provider="bedrock")
    await world.fails()
    assert (await world.fails()).reason == "auth_error"
    assert len(world.desk.server.seen) == 1
    world.desk.clock.sleep(3_610_000)
    await world.asks()


async def test_with_another_key_it_goes_at_once(begin: Begin) -> None:
    world = await begin(NO_MONEY, Reply())
    await world.fails()
    world.desk.keychain.keep("direct", f"{KEY}-another")
    world.client.reload_credentials()
    await world.asks()


async def test_what_they_send_themselves_goes_all_the_same_and_shows_that_it_is_over(
    begin: Begin,
) -> None:
    world = await begin(NO_MONEY, Reply(), Reply())
    await world.fails()
    request = ContextPreviewRequest(task_context=WORK, selection=KINDS)
    shown = await world.client.preview_external_request(request, facts=FACTS)
    await world.client.confirm_external_request(shown.preview_id, shown.confirmation_phrase)
    await world.asks()
    assert len(world.desk.server.seen) == 3


@pytest.mark.parametrize(
    "passes", [Reply(refused("overloaded_error"), 529), Reply(message(stopped="refusal"))]
)
async def test_after_what_passes_by_itself_the_next_one_goes(begin: Begin, passes: Reply) -> None:
    world = await begin(passes, passes, Reply())
    await world.fails(within=2.0)
    before = len(world.desk.server.seen)
    world.desk.server.replies = [Reply()]
    await world.asks()
    assert len(world.desk.server.seen) == before + 1


# -- time, and answers that nobody can use ------------------------------------


async def test_an_answer_that_comes_too_late_is_paid_and_thrown_away(begin: Begin) -> None:
    assert FOR_A_CARD == 8.0
    world = await begin(Reply(held=True))
    error = await world.fails(within=1.0)
    assert (error.reason, error.went) == ("out_of_time", True)
    [before] = world.desk.paper.went.values()
    assert before.came == "", "it is still on its way"
    world.desk.server.let_go()
    await world.settled()
    [went] = world.desk.paper.went.values()
    assert (went.came, went.answer) == (LATE, "")
    assert went.micros == world.desk.spent == 1_200 * 2 + 180 * 10


async def test_an_answer_without_a_step_is_none(begin: Begin) -> None:
    nothing = {**ANSWER, "step": {**dict.fromkeys(STEP), "kind": "nothing"}}
    world = await begin(Reply(message(text(nothing))))
    error = await world.fails()
    assert (error.reason, error.went) == ("no_step", True)
    [went] = world.desk.paper.went.values()
    assert (went.came, json.loads(went.answer)) == ("no_step", nothing)


# -- the book ------------------------------------------------------------------


async def test_it_stands_in_the_book_before_it_leaves(begin: Begin) -> None:
    world = await begin(Reply(held=True))
    asking = asyncio.create_task(world.asks())
    await world.until_it_is_there()
    [went] = world.desk.paper.went.values()
    assert (went.came, went.question.receiver, went.question.model) == (
        "", "Anthropic", "Claude Sonnet 5.6",
    )  # fmt: skip
    assert went.micros == world.desk.spent > 0, "so much it can cost"
    world.desk.server.let_go()
    await asking


async def test_what_cannot_be_written_down_does_not_go(begin: Begin) -> None:
    world = await begin(Reply())
    world.desk.paper.full = True
    error = await world.fails()
    assert (error.reason, error.went) == ("not_written_down", False)
    assert (world.desk.server.seen, world.desk.spent) == ([], 0)


async def test_without_a_book_nothing_goes(sit: Sit) -> None:
    desk = await sit(Reply())
    planner = anthropic_planner.AnthropicPlanner(desk.config, spending=desk.money)
    with pytest.raises(PlannerError, match="not_written_down"):
        await planner.write_plan(outbound())
    assert (desk.server.seen, desk.spent) == ([], 0)


async def test_an_answer_is_one_although_the_book_is_full_by_then(begin: Begin) -> None:
    world = await begin(Reply(held=True))
    asking = asyncio.create_task(world.asks())
    await world.until_it_is_there()
    world.desk.paper.full = True
    world.desk.server.let_go()
    assert (await asking).headline == ANSWER["headline"]
    [went] = world.desk.paper.went.values()
    assert went.came == "", "nobody could say what came of it"


async def test_what_was_sent_twice_stands_there_once_with_the_whole_price(begin: Begin) -> None:
    world = await begin(Reply(message(text("not json"))), Reply())
    await world.asks()
    assert len(world.desk.server.seen) == 2
    [went] = world.desk.paper.went.values()
    assert (went.came, went.micros) == (ANSWERED, 2 * (1_200 * 2 + 180 * 10))


async def test_what_did_not_go_after_all_does_not_stand_there(begin: Begin) -> None:
    world = await begin()
    world.desk.server._server.close()
    error = await world.fails(within=2.0)
    assert (error.reason, error.went) == ("no_connection", False)
    assert world.desk.paper.went == {}

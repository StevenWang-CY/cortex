"""Somebody has said "Go ahead" to an example. What goes is what they said it to, or nothing.

The library that sends is the real one, and a small server stands in the place of the provider."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.providers import PROVIDERS, route
from cortex.libs.ports.went import ANSWERED, LATE
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.libs.schemas.privacy import Standing
from cortex.services.claude import Claude
from cortex.services.llm_engine import anthropic_planner, standing
from cortex.services.llm_engine.client import FOR_A_CARD, PlannerError
from cortex.services.llm_engine.facts import Facts
from cortex.services.llm_engine.last_word import STAYS
from cortex.services.llm_engine.standing import Ahead, given, holds_for
from cortex.tests.support.claude import (
    AGREED,
    ANSWER,
    EDITOR,
    FACTS,
    KEY,
    NEVER,
    NOTHING,
    Desk,
    Reply,
    Sit,
    message,
    refused,
    text,
)
from cortex.tests.support.shelf import Shelf

OPUS = "claude-opus-5-6"


def config(**changes: Any) -> LLMConfig:
    return LLMConfig(privacy=AGREED, **changes)


# -- the permission as a value ----------------------------------------------


def test_it_is_as_large_as_the_example_and_no_larger() -> None:
    said = given(config(provider="bedrock"), code=True, at=5)
    assert (said.code, said.receiver, said.days) == (True, "Amazon Bedrock, in the United States", 0)
    assert holds_for(said, config(provider="bedrock"), code=True) == ""
    assert holds_for(said, config(provider="bedrock"), code=False) == "", "less may always go"
    without = given(config(), code=False, at=5)
    assert holds_for(without, config(), code=False) == ""
    assert holds_for(without, config(), code=True) == "with_the_code"


def test_it_is_over_once_the_list_is_another(monkeypatch: pytest.MonkeyPatch) -> None:
    said = given(config(), code=False, at=5)
    monkeypatch.setattr(standing, "LIST", "3")
    assert holds_for(said, config(), code=False) == "other_terms"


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
        # Of Sonnet nothing is kept there, and of Opus for up to 30 days.
        ({"provider": "bedrock"}, {"provider": "bedrock", "model_default": OPUS}, "kept_longer"),
        ({"provider": "vertex"}, {"provider": "vertex", "model_default": OPUS}, "kept_longer"),
        ({"provider": "bedrock", "model_default": OPUS}, {"provider": "bedrock"}, ""),
        ({"provider": "direct"}, {"provider": "direct", "model_default": OPUS}, ""),
    ],
)
def test_it_is_over_if_somebody_else_would_get_it_or_keep_it_for_longer(
    then: dict[str, Any], now: dict[str, Any], why: str
) -> None:
    assert holds_for(given(config(**then), code=False, at=5), config(**now), code=False) == why


def test_it_is_over_together_with_the_contract_that_was_read_beside_it() -> None:
    contract = AGREED.model_copy(update={"provider_retention_mode": "zero_data_retention_contract"})
    said = given(LLMConfig(privacy=contract), code=False, at=5)
    assert said.days == 0
    assert holds_for(said, config(), code=False) == "kept_longer"


def test_whoever_adds_a_model_has_to_say_how_long_it_is_kept() -> None:
    models = PROVIDERS["direct"].keeps.keys()
    assert all(provider.keeps.keys() == models for provider in PROVIDERS.values())


# -- what goes ---------------------------------------------------------------


class World:
    """Somebody who has said "Go ahead"."""

    def __init__(self, desk: Desk, *, code: bool = False, patience: float = FOR_A_CARD) -> None:
        self.desk = desk
        self.code = code
        self.said: Standing | None = given(desk.config, code=code, at=5)
        self.in_the_way = ""
        self.config = desk.config
        self.tasks: list[asyncio.Task[object]] = []
        self.claude = Claude(
            lambda: self.config, desk.clock, desk.money, self._spawn, store=Shelf(), book=desk.paper,
            code=lambda: self.code, ahead=Ahead(lambda: self.said, lambda: self.in_the_way),
            patience=patience,
        )  # fmt: skip
        self.claude.choose()

    def _spawn(self, work: Coroutine[Any, Any, object], name: str) -> asyncio.Task[object]:
        self.tasks.append(asyncio.create_task(work, name=name))
        return self.tasks[-1]

    async def asks(self, facts: Facts = FACTS, editor: Any = EDITOR) -> InterventionPlan:
        await self.claude.ready()
        return await self.claude.send_unread(self.claude.prepare(facts, editor))

    async def fails(self, *args: Any) -> PlannerError:
        with pytest.raises(PlannerError) as error:
            await self.asks(*args)
        return error.value

    async def sends_it_themselves(self) -> None:
        await self.claude.send(self.claude.prepare(FACTS, EDITOR))

    async def until_it_is_there(self, times: int = 1) -> None:
        async with asyncio.timeout(5):
            while len(self.desk.server.seen) < times:
                await asyncio.sleep(0.005)

    async def settled(self) -> None:
        async with asyncio.timeout(5):
            while getattr(self.claude._planner, "_on_the_way", None):
                await asyncio.sleep(0.005)

    @property
    def methods(self) -> list[str]:
        return [one.method for one in self.desk.server.seen]


Begin = Callable[..., Awaitable[World]]


@pytest.fixture
def begin(sit: Sit) -> Begin:
    async def begun(
        *replies: Reply, code: bool = False, patience: float = FOR_A_CARD, **changes: Any
    ) -> World:
        return World(await sit(*replies, **changes), code=code, patience=patience)

    return begun


async def test_what_goes_is_what_was_agreed_to(begin: Begin) -> None:
    world = await begin(Reply())
    plan = await world.asks()
    assert plan.headline == ANSWER["headline"]
    [arrived] = world.desk.server.seen
    words = arrived.body["messages"][0]["content"]
    assert words.startswith("The same error for eight minutes.\nparser.py, line 88 (Pyright")
    assert "The code in sight" not in words and len(words.split("\n")) == 3
    [(name, went)] = world.desk.paper.went.items()
    assert went.question.words == words and not went.question.read
    assert went.came == ANSWERED and name.startswith("ask_")
    assert went.answer.split("\n") == [
        ANSWER["headline"], ANSWER["summary"], "Open functions in the Python docs, docs.python.org",
    ]
    assert went.micros == world.desk.spent > 0
    assert world.claude.last.came == "works"


async def test_the_code_goes_if_it_was_in_the_example(begin: Begin) -> None:
    world = await begin(Reply(), code=True)
    await world.asks()
    assert "88      return str(count)" in world.desk.server.seen[0].body["messages"][0]["content"]


async def test_to_switch_claude_on_is_no_such_permission(begin: Begin) -> None:
    world = await begin(Reply())
    world.said = None
    error = await world.fails()
    assert (error.reason, error.went) == ("not_allowed", False)
    assert (world.desk.server.seen, world.desk.paper.went) == ([], {})


@pytest.mark.parametrize("why", ["paused", "others_can_see"])
async def test_nothing_goes_unread_while_it_is_paused_or_others_can_see(
    begin: Begin, why: str
) -> None:
    world = await begin(Reply())
    world.in_the_way = why
    assert (await world.fails()).reason == why
    assert world.desk.server.seen == []


async def test_if_it_no_longer_holds_nothing_goes(begin: Begin) -> None:
    """The settings end it at once. If they ever did not, it still would not go."""

    world = await begin(Reply())
    world.said = given(config(provider="bedrock"), code=True, at=5)
    assert (await world.fails()).reason == "another_receiver"
    world.said, world.code = given(world.config, code=False, at=5), True
    assert (await world.fails()).reason == "with_the_code"
    assert world.desk.server.seen == []


async def test_yes_was_said_to_sonnet_and_opus_does_not_read_it(begin: Begin) -> None:
    """An update can bring another model, and nobody has touched a setting."""

    world = await begin(Reply(), provider="bedrock", model_default=OPUS)
    world.said = given(config(provider="bedrock"), code=False, at=5)
    assert (await world.fails()).reason == "kept_longer"
    assert world.desk.server.seen == []


async def test_a_secret_in_the_text_stays_here_although_it_would_be_taken_out(begin: Begin) -> None:
    world = await begin(Reply(), code=True)
    editor = EDITOR.model_copy(update={"visible_code": f'client = connect("{KEY}")'})
    assert (await world.fails(FACTS, editor)).reason == "held_a_secret"
    asked = Facts("The same error.", f"a.py, line 1: refused: api_key={KEY}", "open x, y.org")
    assert (await world.fails(asked)).reason == "held_a_secret"
    assert (world.desk.server.seen, world.desk.paper.went) == ([], {})
    # What does not go along does not matter.
    world.code = False
    await world.asks(FACTS, editor)


async def test_nobody_looks_for_a_key_for_a_card(begin: Begin) -> None:
    """macOS may ask the person for a password then, in the middle of their work."""

    world = await begin(Reply())
    await world.claude.ready()
    planner: Any = world.claude._planner
    planner._state, asked = "credentials_missing", world.desk.keychain.asked
    assert (await world.fails()).reason == "credentials_missing"
    assert world.desk.keychain.asked == asked


# -- taking it back ----------------------------------------------------------


async def test_a_pause_that_is_pressed_while_it_is_on_its_way_breaks_it_off(begin: Begin) -> None:
    world = await begin(NEVER)
    asking = asyncio.create_task(world.fails())
    await world.until_it_is_there()
    world.in_the_way = "paused"
    world.claude.break_off()
    error = await asking
    assert (error.reason, error.went) == ("broken_off", True)
    await world.desk.server.is_left()
    [went] = world.desk.paper.went.values()
    assert (went.came, went.answer) == ("broken_off", "")
    assert went.micros == world.desk.spent > 0, "nobody will ever know what it was"
    assert world.claude.last.came == "", "that says nothing about Claude"


async def test_what_has_not_left_when_it_is_taken_back_does_not_leave(begin: Begin) -> None:
    world = await begin(Reply())
    there, written, reserve = asyncio.Event(), asyncio.Event(), world.desk.money.reserve

    async def slowly(micros: int) -> bool:
        there.set()
        await written.wait()
        return bool(await reserve(micros))

    world.desk.money.reserve = slowly  # type: ignore[method-assign]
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
    world = await begin(NEVER, patience=0.3)
    assert (await world.fails()).reason == "out_of_time"
    world.claude.break_off()
    await world.desk.server.is_left()


async def test_what_somebody_has_read_and_sent_goes_on(begin: Begin) -> None:
    world = await begin(Reply(held=True))
    await world.claude.ready()
    sending = asyncio.create_task(world.sends_it_themselves())
    await world.until_it_is_there()
    world.said, world.in_the_way = None, "paused"
    world.claude.break_off()
    world.desk.server.let_go()
    await sending
    [went] = world.desk.paper.went.values()
    assert went.question.read and went.came == ANSWERED


# -- a refusal that will not pass ----------------------------------------------

REFUSED = Reply(refused("authentication_error"), 401)
YES_IT_WORKS = Reply({"id": "claude", "type": "model"})
NO_MONEY = Reply(refused("billing_error", "Your credit balance is too low"), 402)
WILL_NOT_PASS = {
    "auth_error": REFUSED,
    "workspace_missing": Reply(
        refused("invalid_request_error", "This API key is not scoped to a workspace"), 400
    ),
    "model_unavailable": Reply(refused("not_found_error"), 404),
    "account_limit": NO_MONEY,
    "retention_too_short": Reply(
        refused("invalid_request_error", "your organization must have data retention enabled"), 400
    ),
    "bad_request": Reply(refused("invalid_request_error"), 400),
}


def test_each_of_them_is_tried_here() -> None:
    assert WILL_NOT_PASS.keys() == STAYS


@pytest.mark.parametrize("why", ["auth_error", "workspace_missing", "model_unavailable"])
async def test_after_that_only_a_question_without_a_word_of_theirs_goes(
    begin: Begin, why: str
) -> None:
    world = await begin(*[WILL_NOT_PASS[why]] * 3)
    for _ in range(3):
        assert (await world.fails()).reason == why
    first, *later = world.desk.server.seen
    assert first.method == "POST"
    assert [(one.method, one.path, one.body) for one in later] == [
        ("GET", "/v1/models/claude-sonnet-5-6", b"")
    ] * 2
    assert len(world.desk.paper.went) == 1


async def test_once_the_key_is_taken_again_the_request_goes(begin: Begin) -> None:
    """The network of somebody's hotel had turned it away."""

    world = await begin(REFUSED, YES_IT_WORKS, Reply())
    assert (await world.fails()).went
    assert (await world.asks()).headline == ANSWER["headline"]
    assert world.methods == ["POST", "GET", "POST"]


async def test_if_the_question_reaches_nobody_the_refusal_is_not_forgotten(begin: Begin) -> None:
    """Somebody is on a train for a while. Their key is refused afterwards as it was before."""

    world = await begin(REFUSED, Reply(cut=True), Reply(refused("overloaded_error"), 529), Reply())
    await world.fails()
    for _ in range(2):
        error = await world.fails()
        assert (error.reason, error.went) == ("auth_error", False)
    assert world.methods == ["POST", "GET", "GET"]


@pytest.mark.parametrize("why", ["account_limit", "retention_too_short", "bad_request"])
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
    world = await begin(NO_MONEY, YES_IT_WORKS, Reply())
    await world.fails()
    world.desk.keychain.keep("direct", f"{KEY}-another")
    await world.claude.use_new_key()
    assert world.claude.last.came == "works"
    await world.asks()


async def test_through_somebody_else_it_goes_at_once_as_well(begin: Begin) -> None:
    world = await begin(NO_MONEY, Reply())
    await world.fails()
    world.desk.keychain.keep("bedrock", "ABSK" + "x" * 60)
    world.config = LLMConfig(privacy=AGREED, provider="bedrock")
    world.said = given(world.config, code=False, at=5)
    world.claude.choose()
    assert world.claude.last.came == ""
    await world.asks()


async def test_what_they_send_themselves_goes_all_the_same_and_shows_that_it_is_over(
    begin: Begin,
) -> None:
    world = await begin(NO_MONEY, Reply(), Reply())
    await world.fails()
    await world.sends_it_themselves()
    await world.asks()
    assert len(world.desk.server.seen) == 3


@pytest.mark.parametrize(
    ("passes", "came"),
    [
        (Reply(refused("overloaded_error"), 529, {"retry-after": "30"}), "busy"),
        (Reply(message(stopped="refusal")), "refusal"),
        (Reply(message(text({**ANSWER, "summary": "Call +1 800 555 0199."}))), "unusable"),
    ],
)
async def test_after_what_passes_by_itself_the_next_one_goes(
    begin: Begin, passes: Reply, came: str
) -> None:
    world = await begin(passes, Reply())
    assert (await world.fails()).reason == came == world.claude.last.came
    assert len(world.desk.server.seen) == 1, "nobody asks for the same a second time"
    await world.asks()
    assert (len(world.desk.server.seen), world.claude.last.came) == (2, "works")


# -- what is still known after a restart ----------------------------------------


async def test_after_a_restart_it_is_still_known_and_the_next_one_may_go(begin: Begin) -> None:
    """Whoever starts Cortex again has given reason to think that something is another now."""

    world = await begin(NO_MONEY, Reply())
    await world.fails()
    said = world.claude.last
    again = World(world.desk)
    again.claude._record._store = world.claude._record._store
    await again.claude.load()
    assert again.claude.last == said and said.came == "account_limit"
    await again.asks()


async def test_what_was_said_about_another_way_is_not_said_about_this_one(begin: Begin) -> None:
    world = await begin(NO_MONEY)
    await world.fails()
    again = World(world.desk)
    again.claude._record._store = world.claude._record._store
    again.config = LLMConfig(privacy=AGREED, model_default=OPUS)
    await again.claude.load()
    assert again.claude.last.came == ""


# -- time, and answers that nobody can use ------------------------------------


async def test_an_answer_that_comes_too_late_is_paid_and_thrown_away(begin: Begin) -> None:
    assert FOR_A_CARD == 8.0
    world = await begin(Reply(held=True), patience=0.3)
    error = await world.fails()
    assert (error.reason, error.went) == ("out_of_time", True)
    [before] = world.desk.paper.went.values()
    assert before.came == "", "it is still on its way"
    world.desk.server.let_go()
    await world.settled()
    [went] = world.desk.paper.went.values()
    assert (went.came, went.answer) == (LATE, "")
    assert went.micros == world.desk.spent == 1_200 * 2 + 180 * 10
    assert world.claude.last.came == "out_of_time", "it came to nothing, however good it was"


async def test_what_was_asked_before_the_lid_was_closed_is_about_another_moment(begin: Begin) -> None:
    """The clock of the event loop stands still meanwhile, and knows nothing of three hours."""

    world = await begin(Reply(held=True))
    asking = asyncio.create_task(world.fails())
    await world.until_it_is_there()
    world.desk.clock.sleep(3 * 3_600_000)
    world.desk.server.let_go()
    assert (await asking).reason == "out_of_time"
    [went] = world.desk.paper.went.values()
    assert (went.came, went.answer) == (LATE, "")


async def test_nothing_goes_a_second_time_after_the_lid_was_closed(
    begin: Begin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.2, 0.2))
    world = await begin(Reply(refused("overloaded_error"), 529), Reply())
    asking = asyncio.create_task(world.fails())
    await world.until_it_is_there()
    await world.settled()
    world.desk.clock.sleep(3 * 3_600_000)
    error = await asking
    assert (error.reason, error.first, len(world.desk.server.seen)) == ("out_of_time", "busy", 1)


async def test_if_claude_knows_nothing_better_all_is_well(begin: Begin) -> None:
    world = await begin(Reply(message(text(NOTHING))))
    error = await world.fails()
    assert (error.reason, error.went) == ("no_step", True)
    [went] = world.desk.paper.went.values()
    assert (went.came, world.claude.last.came) == ("no_step", "works")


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
    server: Any = world.desk.server._server
    server.close()
    error = await world.fails()
    assert (error.reason, error.went) == ("no_connection", False)
    assert world.desk.paper.went == {} and world.claude.last.came == "no_connection"


def test_the_way_is_the_same_as_long_as_nothing_about_it_has_changed() -> None:
    assert route(config()) == route(config(daily_cost_budget_usd=3))

"""Within eight seconds there is an answer or none, and whatever was sent is paid for."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.keys import Key, Pass
from cortex.libs.llm.providers import route
from cortex.libs.ports.spending import MICROS, Spent
from cortex.services.llm_engine import anthropic_planner
from cortex.services.llm_engine.anthropic_planner import AnthropicPlanner
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.request import costs_at_most, one_more_fits, request_for
from cortex.tests.support.claude import (
    ANSWER,
    NEVER,
    Desk,
    NoKeychain,
    Reply,
    Sit,
    message,
    outbound,
    refused,
    text,
)

PRICE = 1_200 * 2 + 180 * 10
"""Of the answer that a test gets if it asks for nothing else, in millionths of a dollar."""
WORDS = outbound().words
UNREADABLE = Reply(message(text("not json")))


def most(desk: Desk) -> int:
    return costs_at_most(desk.config, WORDS)


@pytest.fixture
def in_a_hurry(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tenth of a second is enough for a second attempt."""

    monkeypatch.setattr(anthropic_planner, "_LEAST", 0.1)
    monkeypatch.setattr(anthropic_planner, "_PAUSE", (0.0, 0.01))


# -- time -------------------------------------------------------------------


async def test_after_its_time_there_is_no_answer_and_the_late_one_is_paid_and_thrown_away(
    sit: Sit,
) -> None:
    desk = await sit(Reply(after=2.0))
    began = time.monotonic()
    error = await desk.fails(within=0.5)
    assert time.monotonic() - began < 1.5
    assert (error.reason, error.went, error.first) == ("out_of_time", True, "")
    assert desk.spent == most(desk), "until somebody knows better"
    await desk.settled()
    assert desk.spent == PRICE
    assert len(desk.server.seen) == 1


async def test_a_second_attempt_needs_enough_time_to_come_to_something(sit: Sit) -> None:
    busy = Reply(refused("overloaded_error"), 529)
    desk = await sit(busy, Reply())
    error = await desk.fails(within=2.9)
    assert (error.reason, error.first, len(desk.server.seen)) == ("busy", "", 1)
    desk.server.replies = [busy, Reply()]
    assert (await desk.asks(within=5.0)).headline == ANSWER["headline"]


@pytest.mark.usefixtures("in_a_hurry")
async def test_it_waits_as_long_as_the_provider_says_or_not_at_all(sit: Sit) -> None:
    def later(seconds: str) -> Reply:
        return Reply(refused("rate_limit_error"), 429, {"retry-after": seconds})

    desk = await sit(later("0.4"), Reply())
    began = time.monotonic()
    await desk.asks()
    assert time.monotonic() - began >= 0.4
    desk.server.replies = [later("30"), Reply()]
    began = time.monotonic()
    error = await desk.fails()
    assert time.monotonic() - began < 6, "it cannot be waited for, so nobody waits"
    assert (error.reason, len(desk.server.replies)) == ("busy", 1)
    desk.server.replies = [later("Thu, 24 Dec 2026 12:00:00 GMT"), Reply()]
    await desk.asks()


@pytest.mark.usefixtures("in_a_hurry")
async def test_if_the_second_attempt_takes_too_long_the_error_says_how_the_first_ended(
    sit: Sit,
) -> None:
    desk = await sit(UNREADABLE, NEVER)
    error = await desk.fails(within=1.5)
    assert (error.reason, error.first, error.went) == ("out_of_time", "invalid_response", True)


async def test_a_request_that_nobody_ends_ends_by_itself(
    sit: Sit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic_planner, "_ENDS", 1.0)
    desk = await sit(NEVER)
    await desk.fails(within=0.5)
    await desk.settled()
    await desk.server.is_left()
    assert desk.spent == most(desk)


# -- whoever stops waiting --------------------------------------------------


async def test_somebody_who_gives_up_after_a_second_still_pays_what_it_cost(sit: Sit) -> None:
    desk = await sit(Reply(after=2.0))
    asking = asyncio.create_task(desk.asks())
    await asyncio.sleep(1)
    asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asking
    assert desk.spent == most(desk)
    await desk.settled()
    await desk.server.is_left()
    assert desk.spent == PRICE


async def test_what_has_not_left_when_nobody_waits_any_more_does_not_leave(
    sit: Sit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise "it did not go" would be said about something that goes a moment later."""

    shown = threading.Event()

    def slowly(self: Key) -> Pass:
        shown.wait(5)
        return Pass(self.value)

    monkeypatch.setattr(Key, "show", slowly)
    desk = await sit(Reply())
    error = await desk.fails(within=0.1)
    assert (error.reason, error.went) == ("out_of_time", False)
    shown.set()
    await desk.settled()
    await asyncio.sleep(0.3)
    assert (desk.server.seen, desk.spent) == ([], 0)


async def test_what_is_on_its_way_can_be_broken_off(sit: Sit) -> None:
    desk = await sit(NEVER)
    asking = asyncio.create_task(desk.fails())
    while not desk.server.seen:
        await asyncio.sleep(0.005)
    await desk.planner.close()
    error = await asking
    assert (error.reason, error.went) == ("broken_off", True)
    assert desk.spent == most(desk), "nobody will ever know what it was"
    await desk.server.is_left()
    await desk.planner.close()


async def test_a_late_one_is_broken_off_too(sit: Sit) -> None:
    desk = await sit(NEVER)
    await desk.fails(within=0.5)
    assert desk.server.left == 0
    await desk.planner.close()
    await desk.server.is_left()


async def test_a_mistake_of_our_own_is_told_like_any_other_and_repeats_nothing(
    sit: Sit, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def breaks(*_: object) -> None:
        raise ValueError("somebody's words")

    monkeypatch.setattr(anthropic_planner, "request_for", breaks)
    desk = await sit(Reply())
    error = await desk.fails()
    assert (error.reason, error.went, desk.spent) == ("failed", False, 0)
    assert error.__context__ is None
    assert "ValueError" in caplog.text and "somebody's words" not in caplog.text


# -- the limit --------------------------------------------------------------


async def test_at_the_limit_nothing_goes(sit: Sit) -> None:
    desk = await sit(Reply(), dollars=0.0001)
    error = await desk.fails()
    assert (error.reason, error.went) == ("budget_reached", False)
    assert (desk.server.seen, desk.spent) == ([], 0)


async def test_without_a_limit_it_goes(sit: Sit) -> None:
    desk = await sit(Reply(), dollars=None)
    await desk.asks()
    assert desk.spent == PRICE


async def test_if_nobody_keeps_account_nothing_goes(sit: Sit) -> None:
    desk = await sit(Reply())
    planner = AnthropicPlanner(desk.config)
    with pytest.raises(PlannerError) as error:
        await planner.write_plan(outbound())
    assert (error.value.reason, error.value.went) == ("budget_unaccountable", False)

    async def breaks(micros: int) -> bool:
        raise OSError("the disk is full")

    desk.money.reserve = breaks  # type: ignore[method-assign]
    assert (await desk.fails()).reason == "budget_unaccountable"
    assert desk.server.seen == []


@pytest.mark.parametrize("first", [UNREADABLE, Reply(cut=True)], ids=["unreadable", "cut off"])
async def test_if_a_second_attempt_cannot_be_paid_the_first_one_is_told(
    sit: Sit, first: Reply
) -> None:
    """It went, and that is what somebody has to hear, and not that there is a limit."""

    desk = await sit(first, Reply())
    desk.allow((most(desk) + 100) / MICROS)
    error = await desk.fails()
    assert (error.reason, error.went) == (
        "invalid_response" if first is UNREADABLE else "no_answer", True,
    )  # fmt: skip
    assert len(desk.server.seen) == 1


async def test_while_it_is_on_its_way_the_most_it_can_cost_is_set_aside(sit: Sit) -> None:
    desk = await sit(Reply(after=0.2))
    asking = asyncio.create_task(desk.asks())
    while not desk.server.seen:
        await asyncio.sleep(0.005)
    assert desk.spent == most(desk) > PRICE
    await asking
    assert desk.spent == PRICE


# -- what it has cost -------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "config"),
    [
        (Reply(cut=True), {}),
        (Reply(message(usage=None)), {}),
        (Reply(message(usage={"input_tokens": 12})), {}),
        (Reply(message(usage={"input_tokens": 12, "output_tokens": -3})), {}),
        (Reply({}), {}),
        (Reply("<html>", kind="text/html"), {}),
        (Reply(refused("timeout_error"), 504), {}),
        (Reply(refused("timeout_error"), 408), {}),
        (Reply(refused("timeout_error"), 500), {}),
        (
            Reply({"message": "the response could not be completed to match the schema"}, 400),
            {"provider": "bedrock"},
        ),
    ],
)
async def test_whatever_nobody_can_say_counts_at_the_most_it_can_have_been(
    sit: Sit, reply: Reply, config: dict[str, Any]
) -> None:
    desk = await sit(reply, Reply(refused("not_found_error"), 404), **config)
    try:
        await desk.asks()
    except PlannerError:
        pass
    assert desk.spent == most(desk)


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 409, 413, 429, 500, 503, 529])
async def test_what_a_provider_turns_away_costs_nothing(sit: Sit, status: int) -> None:
    desk = await sit(Reply(refused("an_error"), status), Reply(refused("not_found_error"), 404))
    await desk.fails()
    assert desk.spent == 0


async def test_an_answer_nobody_can_use_is_paid_like_a_good_one(sit: Sit) -> None:
    desk = await sit(UNREADABLE, Reply(message(stopped="schema_enforcement_failed")))
    await desk.fails()
    assert desk.spent == 2 * PRICE
    desk = await sit(Reply(message(stopped="refusal", content=[])))
    await desk.fails()
    assert desk.spent == PRICE


async def test_to_stay_in_one_part_of_the_world_costs_a_tenth_more(sit: Sit) -> None:
    for region, price in ("us-east-2", round(PRICE * 1.1)), ("eu-west-1", PRICE):
        desk = await sit(Reply(), provider="bedrock", bedrock={"aws_region": region})
        await desk.asks()
        assert desk.spent == price, region


async def test_what_came_out_of_a_cache_has_a_price_of_its_own(sit: Sit) -> None:
    used = {
        "input_tokens": 100, "output_tokens": 10,
        "cache_read_input_tokens": 1_000, "cache_creation_input_tokens": 400,
    }  # fmt: skip
    for model, price in (
        ("claude-sonnet-5-6", 100 * 2 + 10 * 10 + 1_000 * 0.10 + 400 * 2.50),
        ("claude-opus-5-6", 100 * 4 + 10 * 20 + 1_000 * 0.20 + 400 * 5.00),
        ("claude-haiku-5-5", 100 * 0.10 + 10 * 0.50 + 1_000 * 0.01 + 400 * 0.125),
    ):
        desk = await sit(Reply(message(usage=used)), model_default=model)
        await desk.asks()
        assert desk.spent == price, model


# -- whether another one fits -----------------------------------------------


def test_another_one_fits_as_long_as_its_most_can_be_set_aside() -> None:
    config = LLMConfig()
    price = costs_at_most(config)
    assert one_more_fits(Spent(0, price), config)
    assert not one_more_fits(Spent(1, price), config)
    assert one_more_fits(Spent(10**12, None), config), "there is no limit"


async def test_whoever_is_told_that_one_fits_is_not_turned_away(sit: Sit) -> None:
    """Up to the usual size, which is a page of code and thirty tabs."""

    desk = await sit(Reply(), Reply())
    desk.allow(costs_at_most(desk.config) / MICROS)
    assert one_more_fits(desk.money.spent(), desk.config)
    await desk.asks(what=replace(outbound(), words="x" * 8_000))
    assert not one_more_fits(desk.money.spent(), desk.config)
    error = await desk.fails(what=replace(outbound(), words="x" * 8_000))
    assert (error.reason, error.went) == ("budget_reached", False)


@pytest.mark.parametrize(
    "said", ["{[(:;)]}" * 1_000, "名前を変える" * 400], ids=["signs", "Japanese"]
)
async def test_the_limit_holds_if_every_byte_is_a_token_and_the_answer_is_as_long_as_it_can_be(
    sit: Sit, said: str
) -> None:
    body = request_for(route(LLMConfig()), said)
    asked = len(f"{body['system']}{json.dumps(body['output_config'])}{said}".encode())
    desk = await sit(
        Reply(message(usage={"input_tokens": asked, "output_tokens": body["max_tokens"]}))
    )
    desk.allow(costs_at_most(desk.config, said) / MICROS)
    await desk.asks(what=replace(outbound(), words=said))
    spent = desk.money.spent()
    assert spent.limit is not None and spent.limit * 0.95 < spent.micros <= spent.limit


# -- without a key ----------------------------------------------------------


def test_a_planner_without_a_key_loads_nothing_and_says_so(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "cortex.libs.llm.wire.load", lambda: pytest.fail("there is nobody to be asked")
    )
    monkeypatch.setenv("CLOUDSDK_CONFIG", str(tmp_path))
    keychain = NoKeychain(monkeypatch)
    for provider in ("direct", "bedrock", "vertex"):
        planner = AnthropicPlanner(LLMConfig(provider=provider))  # type: ignore[arg-type]
        assert planner.state == "credentials_missing"
        assert not planner.reload_credentials()
    keychain.silent = True
    assert AnthropicPlanner(LLMConfig()).state == "keychain_silent"

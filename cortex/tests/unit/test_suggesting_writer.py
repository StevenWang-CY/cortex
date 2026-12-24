"""Claude may write a better plan. Nobody depends on it."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.context import EditorContext
from cortex.libs.schemas.intervention import InterventionPlan, SuggestedAction
from cortex.scripts.request_contracts import PLAN
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Facts, Outbound
from cortex.services.noticing import Noticed, Question
from cortex.services.suggesting.writer import AGAIN, FRESH, ClaudeWriter, Written, facts_of, signed
from cortex.tests.support.claude import WORK

NOTICED = Noticed(
    rule="same error",
    about="parser.py",
    headline="The same error for eight minutes.",
    summary="'str' object is not callable",
    step=SuggestedAction(
        action_type="open_url", target="https://github.com/microsoft/pyright",
        label="reportCallIssue in the Pyright manual",
    ),
    reasons=("The error came up at 15:19.",),
    why_step="It is the page that Pyright names for it.",
    question=Question("parser.py, line 88: 'str' object is not callable", "/shop/parser.py", 88),
)  # fmt: skip
FACTS = Facts(
    "The same error for eight minutes.", "parser.py, line 88: 'str' object is not callable",
    "open reportCallIssue in the Pyright manual, github.com", "same error",
    ("The error came up at 15:19.",), "/shop/parser.py", 88,
)  # fmt: skip


class Claude:
    """Whoever sends a request that nobody has read."""

    def __init__(self, answer: InterventionPlan | Exception | None = PLAN) -> None:
        self.answer = answer
        self.asked: list[tuple[Facts, EditorContext | None]] = []
        self.sent: list[Outbound] = []
        self.may_answer = asyncio.Event()
        if answer is not None:
            self.may_answer.set()

    def prepare(self, facts: Facts, editor: EditorContext | None) -> Outbound:
        self.asked.append((facts, editor))
        return Outbound(f"ask_{len(self.asked)}", facts.question)

    async def send_unread(self, outbound: Outbound) -> InterventionPlan:
        self.sent.append(outbound)
        await self.may_answer.wait()
        if isinstance(self.answer, Exception):
            raise self.answer
        assert self.answer is not None
        return self.answer


async def test_claude_is_told_what_was_noticed_and_what_cortex_would_do() -> None:
    claude = Claude()
    written = await ClaudeWriter(claude, FakeClock()).better(NOTICED, WORK)
    assert claude.asked == [(FACTS, WORK.editor_context)]
    assert written is not None and written.plan is not None
    assert (written.request, written.plan.headline) == ("ask_1", PLAN.headline)


async def test_the_card_has_the_reasons_of_cortex_and_not_the_one_for_its_own_step() -> None:
    """The button leads somewhere else by then."""

    written = await ClaudeWriter(Claude(), FakeClock()).better(NOTICED, WORK)
    assert written is not None and written.plan is not None
    assert written.plan.causal_explanation == "The error came up at 15:19."
    assert written.plan.metadata == {"source": "claude", "rule": "same error"}
    assert signed(PLAN, FACTS).suggested_actions == PLAN.suggested_actions


async def test_about_what_claude_is_never_asked_nothing_is_even_prepared() -> None:
    claude, noticed = Claude(), replace(NOTICED, rule="adrift", question=None)
    assert facts_of(noticed) is None
    assert await ClaudeWriter(claude, FakeClock()).better(noticed, WORK) is None
    assert (claude.asked, claude.sent) == ([], [])


@pytest.mark.parametrize(
    ("error", "request_"),
    [
        (PlannerError("refusal", went=True), "ask_1"), (PlannerError("no_step", went=True), "ask_1"),
        (PlannerError("budget_reached"), ""), (PlannerError("paused"), ""),
        # Nobody can tell whether this one went.
        (RuntimeError("nobody expected this"), "ask_1"),
    ],
)  # fmt: skip
async def test_without_an_answer_it_says_whether_one_went(error: Exception, request_: str) -> None:
    """The list of what went says of each that the step of Cortex came instead."""

    asks = ClaudeWriter(Claude(error), FakeClock())
    assert await asks.better(NOTICED, WORK) == Written(request_, None)


@pytest.mark.parametrize("why", ["claude_is_off", "not_allowed"])
async def test_if_nobody_has_allowed_it_nobody_was_to_be_asked(why: str) -> None:
    assert await ClaudeWriter(Claude(PlannerError(why)), FakeClock()).better(NOTICED, WORK) is None


async def test_whoever_stops_cortex_is_not_kept_waiting() -> None:
    claude = Claude(None)
    writing = asyncio.create_task(ClaudeWriter(claude, FakeClock()).better(NOTICED, WORK))
    while not claude.sent:
        await asyncio.sleep(0)
    writing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await writing


# -- one suggestion is one request --------------------------------------------


def plan_of(written: Written | None) -> InterventionPlan:
    assert written is not None and written.plan is not None
    return written.plan


async def test_what_came_back_waits_with_the_card_and_nobody_is_asked_again() -> None:
    """Somebody has begun to type while Claude wrote, so the card came to nothing."""

    clock, claude = FakeClock(), Claude()
    asks = ClaudeWriter(claude, clock)
    first = plan_of(await asks.better(NOTICED, WORK))
    first.causal_explanation = "whoever got it writes something into it"
    clock.sleep((FRESH - 1) * 1000)
    again = plan_of(await asks.better(NOTICED, WORK))
    assert len(claude.sent) == 1
    assert (again.headline, again.causal_explanation) == (
        first.headline, "The error came up at 15:19.",
    )  # fmt: skip
    assert again.intervention_id != first.intervention_id, "the first one was given up"


async def test_whoever_wants_the_same_before_the_answer_is_there_waits_for_it() -> None:
    claude = Claude()
    claude.may_answer.clear()
    asks = ClaudeWriter(claude, FakeClock())
    both = [asyncio.create_task(asks.better(NOTICED, WORK)) for _ in range(2)]
    while not claude.sent:
        await asyncio.sleep(0)
    claude.may_answer.set()
    one, other = plan_of(await both[0]), plan_of(await both[1])
    assert one.headline == other.headline and one.intervention_id != other.intervention_id
    assert len(claude.sent) == 1


async def test_after_ten_minutes_the_rule_speaks_and_after_four_hours_claude_is_asked_anew() -> None:
    clock, claude = FakeClock(), Claude()
    asks = ClaudeWriter(claude, clock)
    await asks.better(NOTICED, WORK)
    clock.sleep(FRESH * 1000)
    assert await asks.better(NOTICED, WORK) == Written("ask_1", None)
    clock.sleep((AGAIN - FRESH - 1) * 1000)
    assert await asks.better(NOTICED, WORK) == Written("ask_1", None)
    assert len(claude.sent) == 1
    clock.sleep(1000)
    assert plan_of(await asks.better(NOTICED, WORK))
    assert len(claude.sent) == 2


@pytest.mark.parametrize(
    ("error", "asked"),
    [
        (PlannerError("no_step", went=True), 1), (PlannerError("busy", went=True), 1),
        (PlannerError("no_connection"), 2), (PlannerError("paused"), 2),
        (RuntimeError("nobody expected this"), 1),
    ],
)  # fmt: skip
async def test_what_went_for_nothing_does_not_go_a_second_time(error: Exception, asked: int) -> None:
    claude = Claude(error)
    asks = ClaudeWriter(claude, FakeClock())
    for _ in range(2):
        written = await asks.better(NOTICED, WORK)
        assert written is not None and written.plan is None
    assert len(claude.sent) == asked


@pytest.mark.parametrize(
    ("then", "asked"),
    [
        (lambda asks: None, 1),
        (lambda asks: asks.forget(), 2),
    ],
    ids=["kept", "forgotten"],
)
async def test_what_was_asked_can_be_forgotten(then: Callable[[Any], object], asked: int) -> None:
    claude = Claude()
    asks = ClaudeWriter(claude, FakeClock())
    await asks.better(NOTICED, WORK)
    then(asks)
    await asks.better(NOTICED, WORK)
    assert len(claude.sent) == asked


async def test_something_else_is_another_question() -> None:
    claude = Claude()
    asks = ClaudeWriter(claude, FakeClock())
    await asks.better(NOTICED, WORK)
    await asks.better(replace(NOTICED, about="lexer.py"), WORK)
    assert len(claude.sent) == 2

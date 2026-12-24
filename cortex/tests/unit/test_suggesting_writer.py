"""Claude may write a better plan. Nobody depends on it."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.context import BrowserContext, TabInfo, TaskContext
from cortex.libs.schemas.intervention import (
    InterventionPlan,
    MicroStep,
    SuggestedAction,
    UIPlan,
)
from cortex.services.llm_engine.client import PlannerError
from cortex.services.llm_engine.facts import Facts
from cortex.services.noticing import Noticed
from cortex.services.suggesting import ClaudeWriter
from cortex.services.suggesting.writer import AGAIN, FRESH, Planner

NOTICED = Noticed(
    rule="same error",
    about="parser.py",
    headline="The same error for eight minutes.",
    summary="parser.py, line 88: 'str' object is not callable",
    step=SuggestedAction(action_type="search_error", target="words", label="Search for words"),
    reasons=("It appeared eight minutes ago.", "You have worked with it in sight."),
)
TABS = TaskContext(
    active_app="vscode",
    goal="",
    editor_context=None,
    browser_context=BrowserContext(
        active_tab_title="Rain",
        active_tab_url="https://www.youtube.com",
        all_tabs=[
            TabInfo(tab_id=4, page="aaaa000000000004", title="Rain", url="https://www.youtube.com"),
            TabInfo(tab_id=9, page="aaaa000000000009", title="str.split", url="https://docs.python.org"),
        ],
    ),
)


def plan(**changes: Any) -> InterventionPlan:
    return InterventionPlan(
        **{
            "level": "overlay_only",
            "headline": "A name hides the function str.",
            "situation_summary": "Line 80 gives a variable the name str.",
            "primary_focus": "Built-in names",
            "micro_steps": [MicroStep.model_validate({"text": "Built-in names"})],
            "ui_plan": UIPlan.model_validate({}),
            "suggested_actions": [
                SuggestedAction(
                    action_type="open_url",
                    target="https://docs.python.org/3/library/functions.html",
                    label="Built-in functions",
                )
            ],
            **changes,
        }
    )


class Claude:
    def __init__(self, answer: InterventionPlan | Exception | None) -> None:
        self.answer = answer
        self.told: list[tuple[Facts, TaskContext]] = []

    async def write_plan(self, facts: Facts, context: TaskContext) -> InterventionPlan:
        self.told.append((facts, context))
        if self.answer is None:
            await asyncio.Event().wait()
        if isinstance(self.answer, Exception):
            raise self.answer
        assert self.answer is not None
        return self.answer


def writer(claude: Planner, clock: FakeClock | None = None, **more: Any) -> ClaudeWriter:
    return ClaudeWriter(lambda: claude, clock or FakeClock(), **more)


async def test_claude_is_told_what_the_rule_noticed() -> None:
    claude = Claude(plan())
    written = await writer(claude).better(NOTICED, TABS)
    facts = Facts(NOTICED.headline, NOTICED.summary, NOTICED.reasons, "same error")
    assert claude.told == [(facts, TABS)]
    assert written is not None
    assert written.headline == "A name hides the function str."
    assert written.metadata == {"source": "claude", "rule": "same error"}


async def test_a_tab_that_is_meant_by_its_place_gets_its_name() -> None:
    step = SuggestedAction(action_type="highlight_tab", tab_index=1, label="str.split")
    written = await writer(Claude(plan(suggested_actions=[step]))).better(NOTICED, TABS)
    assert written is not None
    [named] = written.suggested_actions
    assert (named.metadata["tab_id"], named.metadata["page"]) == (9, "aaaa000000000009")
    assert named.metadata["site"] == "https://docs.python.org"


async def test_a_tab_that_is_not_there_is_no_step() -> None:
    step = SuggestedAction(action_type="highlight_tab", tab_index=5, label="str.split")
    written = await writer(Claude(plan(suggested_actions=[step]))).better(NOTICED, TABS)
    assert written is not None
    assert written.suggested_actions == []


@pytest.mark.parametrize(
    "answer",
    [
        PlannerError("refusal"),
        PlannerError("budget_reached", "today's limit is reached"),
        RuntimeError("nobody expected this"),
        plan(headline=" ".join(["word"] * 16)),
        plan(situation_summary=" "),
    ],
)
async def test_whatever_cannot_be_used_is_none(answer: InterventionPlan | Exception) -> None:
    assert await writer(Claude(answer)).better(NOTICED, TABS) is None


async def test_nobody_waits_for_long() -> None:
    async with asyncio.timeout(1):
        assert await writer(Claude(None), patience=0.01).better(NOTICED, TABS) is None


async def test_whoever_stops_cortex_is_not_kept_waiting() -> None:
    claude = Claude(None)
    writing = asyncio.create_task(writer(claude, patience=60).better(NOTICED, TABS))
    while not claude.told:
        await asyncio.sleep(0)
    writing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await writing


async def test_after_a_change_in_the_settings_somebody_else_is_asked() -> None:
    planners = [Claude(PlannerError("claude_is_off")), Claude(plan())]
    asks = ClaudeWriter(lambda: planners[0], FakeClock())
    assert await asks.better(NOTICED, TABS) is None
    del planners[0]
    assert await asks.better(NOTICED, TABS) is not None


# -- one suggestion is one request --------------------------------------------


async def test_what_came_back_waits_with_the_card_and_nobody_is_asked_again() -> None:
    """Somebody has begun to type while Claude wrote, so the card came to nothing."""

    clock, claude = FakeClock(), Claude(plan())
    asks = writer(claude, clock)
    first = await asks.better(NOTICED, TABS)
    assert first is not None
    first.causal_explanation = "whoever got it writes something into it"
    clock.sleep((FRESH - 1) * 1000)
    again = await asks.better(NOTICED, TABS)
    assert again is not None and len(claude.told) == 1
    assert (again.headline, again.causal_explanation) == (first.headline, "")
    assert again.intervention_id != first.intervention_id, "the first one was given up"


async def test_whoever_wants_the_same_before_the_answer_is_there_waits_for_it() -> None:
    claude, may_answer = Claude(plan()), asyncio.Event()

    class Slow:
        async def write_plan(self, facts: Facts, context: TaskContext) -> InterventionPlan:
            written = await claude.write_plan(facts, context)
            await may_answer.wait()
            return written

    asks = writer(Slow())
    both = [asyncio.create_task(asks.better(NOTICED, TABS)) for _ in range(2)]
    while not claude.told:
        await asyncio.sleep(0)
    may_answer.set()
    one, other = await both[0], await both[1]
    assert one is not None and other is not None and one.headline == other.headline
    assert one.intervention_id != other.intervention_id and len(claude.told) == 1


async def test_after_ten_minutes_the_rule_speaks_and_after_four_hours_claude_is_asked_anew() -> None:
    clock, claude = FakeClock(), Claude(plan())
    asks = writer(claude, clock)
    await asks.better(NOTICED, TABS)
    clock.sleep(FRESH * 1000)
    assert await asks.better(NOTICED, TABS) is None
    clock.sleep((AGAIN - FRESH - 1) * 1000)
    assert await asks.better(NOTICED, TABS) is None
    assert len(claude.told) == 1
    clock.sleep(1000)
    assert await asks.better(NOTICED, TABS) is not None
    assert len(claude.told) == 2


@pytest.mark.parametrize(
    ("error", "asked"),
    [
        (PlannerError("no_step", went=True), 1), (PlannerError("busy", went=True), 1),
        (PlannerError("no_connection"), 2), (PlannerError("paused"), 2),
        # Nobody can tell whether this one went.
        (RuntimeError("nobody expected this"), 1),
    ],
)  # fmt: skip
async def test_what_went_for_nothing_does_not_go_a_second_time(error: Exception, asked: int) -> None:
    claude = Claude(error)
    asks = writer(claude)
    for _ in range(2):
        assert await asks.better(NOTICED, TABS) is None
    assert len(claude.told) == asked


async def test_something_else_is_another_question() -> None:
    claude = Claude(plan())
    asks = writer(claude)
    await asks.better(NOTICED, TABS)
    await asks.better(replace(NOTICED, about="lexer.py"), TABS)
    assert len(claude.told) == 2


async def test_a_step_to_a_tab_that_has_been_closed_since_is_not_offered() -> None:
    step = SuggestedAction(action_type="highlight_tab", tab_index=1, label="str.split")
    claude = Claude(plan(suggested_actions=[step]))
    asks = writer(claude)
    assert await asks.better(NOTICED, TABS) is not None
    closed = TABS.model_copy(deep=True)
    assert closed.browser_context is not None
    del closed.browser_context.all_tabs[1]
    assert await asks.better(NOTICED, closed) is None
    assert await asks.better(NOTICED, TABS) is not None
    assert len(claude.told) == 1


async def test_what_was_asked_can_be_forgotten() -> None:
    claude = Claude(plan())
    asks = writer(claude)
    await asks.better(NOTICED, TABS)
    asks.forget()
    await asks.better(NOTICED, TABS)
    assert len(claude.told) == 2

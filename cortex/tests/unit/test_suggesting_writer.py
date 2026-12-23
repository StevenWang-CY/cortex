"""Claude may write a better plan. Nobody depends on it."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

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


async def test_claude_is_told_what_the_rule_noticed() -> None:
    claude = Claude(plan())
    written = await ClaudeWriter(lambda: claude).better(NOTICED, TABS)
    assert claude.told == [(Facts(NOTICED.headline, NOTICED.summary, NOTICED.reasons), TABS)]
    assert written is not None
    assert written.headline == "A name hides the function str."
    assert written.metadata == {"source": "claude", "rule": "same error"}


async def test_a_tab_that_is_meant_by_its_place_gets_its_name() -> None:
    step = SuggestedAction(action_type="highlight_tab", tab_index=1, label="str.split")
    written = await ClaudeWriter(lambda: Claude(plan(suggested_actions=[step]))).better(NOTICED, TABS)
    assert written is not None
    [named] = written.suggested_actions
    assert (named.metadata["tab_id"], named.metadata["page"]) == (9, "aaaa000000000009")
    assert named.metadata["site"] == "https://docs.python.org"


async def test_a_tab_that_is_not_there_is_no_step() -> None:
    step = SuggestedAction(action_type="highlight_tab", tab_index=5, label="str.split")
    written = await ClaudeWriter(lambda: Claude(plan(suggested_actions=[step]))).better(NOTICED, TABS)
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
    assert await ClaudeWriter(lambda: Claude(answer)).better(NOTICED, TABS) is None


async def test_nobody_waits_for_long() -> None:
    writer = ClaudeWriter(lambda: Claude(None), patience=0.01)
    async with asyncio.timeout(1):
        assert await writer.better(NOTICED, TABS) is None


async def test_whoever_stops_cortex_is_not_kept_waiting() -> None:
    claude = Claude(None)
    writing = asyncio.create_task(ClaudeWriter(lambda: claude, patience=60).better(NOTICED, TABS))
    while not claude.told:
        await asyncio.sleep(0)
    writing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await writing


async def test_after_a_change_in_the_settings_somebody_else_is_asked() -> None:
    planners = [Claude(PlannerError("claude_is_off")), Claude(plan())]
    writer = ClaudeWriter(lambda: planners[0])
    assert await writer.better(NOTICED, TABS) is None
    del planners[0]
    assert await writer.better(NOTICED, TABS) is not None
